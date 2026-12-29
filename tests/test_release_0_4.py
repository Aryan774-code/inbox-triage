"""Tests for 0.4.0: the machine contract (JSON on standard output, exit codes,
the Python entry point), the configurable Claude address, and the rule fixes
found by reading the misfiled messages of the evaluation set."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import types
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import inbox_triage
from inbox_triage import SCHEMA_VERSION, triage_path
from inbox_triage.cli import main
from inbox_triage.extract import clean_body, extract_action_items, extract_due_dates, strip_quoted
from inbox_triage.llm import (
    LLMConfigError,
    describe_base_url,
    is_plain_http_to_another_machine,
    resolve_base_url,
)
from inbox_triage.rules import RuleClassifier, RuleConfigError

from .conftest import make_email
from .stub_api import stub_api

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "docs" / "digest.schema.json").read_text(encoding="utf-8"))
FAKE_KEY = "sk-test-not-a-real-key-0123456789"


# --- a small JSON Schema checker (the subset docs/digest.schema.json uses) ----------

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "boolean": (bool,),
    "null": (type(None),),
}


def _problems(value: Any, schema: dict[str, Any], where: str = "$") -> list[str]:
    known = {"$schema", "title", "type", "required", "properties", "additionalProperties",
             "items", "enum", "const", "pattern", "minimum", "maximum"}  # fmt: skip
    assert set(schema) <= known, f"the checker does not know {set(schema) - known}"
    found: list[str] = []
    if "const" in schema and value != schema["const"]:
        found.append(f"{where}: expected {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: {value!r} is not one of {schema['enum']}")
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        is_bool = isinstance(value, bool)
        if not any(
            isinstance(value, _TYPES[name]) and (name == "boolean" or not is_bool) for name in names
        ):
            return [*found, f"{where}: expected {names}, got {type(value).__name__}"]
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        found.append(f"{where}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            found.append(f"{where}: {value} is below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            found.append(f"{where}: {value} is above {schema['maximum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                found.append(f"{where}: missing {key!r}")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties")
        for key, item in value.items():
            if key in properties:
                found += _problems(item, properties[key], f"{where}.{key}")
            elif isinstance(extra, dict):
                found += _problems(item, extra, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += _problems(item, schema["items"], f"{where}[{index}]")
    return found


def _documented_keys(schema: dict[str, Any]) -> Any:
    """The key names the schema lists, as a nested structure for comparison."""
    if "properties" in schema:
        return {key: _documented_keys(sub) for key, sub in schema["properties"].items()}
    if "items" in schema:
        return [_documented_keys(schema["items"])]
    return None


def _actual_keys(value: Any, schema: dict[str, Any]) -> Any:
    if isinstance(value, dict) and "properties" in schema:
        return {key: _actual_keys(item, schema["properties"].get(key, {})) for key, item in value.items()}
    if isinstance(value, list) and "items" in schema:
        merged: Any = None
        for item in value:
            keys = _actual_keys(item, schema["items"])
            merged = keys if merged is None else _merge(merged, keys)
        return [merged]
    return None


def _merge(a: Any, b: Any) -> Any:
    if isinstance(a, dict) and isinstance(b, dict):
        return {key: _merge(a.get(key), b.get(key)) for key in {*a, *b}}
    if isinstance(a, list) and isinstance(b, list):
        return [_merge(a[0], b[0])]
    return a if a is not None else b


def test_the_checker_itself_rejects_a_wrong_document() -> None:
    assert _problems({"schema_version": 2}, SCHEMA)
    assert _problems({"a": True}, {"type": "object", "properties": {"a": {"type": "integer"}}})
    assert _problems([{"status": "late"}], {"type": "array", "items": SCHEMA["properties"]["messages"]["items"]["properties"]["due"]["items"]})  # noqa: E501


# --- the command, run as another program would run it ------------------------------


def _cli(*args: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    """Run ``python -m inbox_triage`` with an argument list, never through a shell."""
    environment = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY")}
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "TRIAGE_MODEL"):
        environment.pop(name, None)
    environment["NO_PROXY"] = "127.0.0.1,localhost"
    environment.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "inbox_triage", *args],
        cwd=cwd,
        env=environment,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _mailbox(folder: Path, *names: str, line_ending: bytes = b"\n") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        text = (
            f"From: Sam Example <sam@example.com>\nSubject: {name}\n"
            f"Date: Mon, 28 Dec 2026 08:00:00 +0000\nMessage-ID: <{name}@mail.example.com>\n\n"
            "Could you send the report by 30 December 2026?\n"
        )
        (folder / f"{name}.eml").write_bytes(text.encode().replace(b"\n", line_ending))
    return folder


def test_json_on_standard_output_is_only_json_and_matches_the_schema(
    tmp_path: Path, samples_dir: Path
) -> None:
    done = _cli("run", str(samples_dir), "--json", "-", "--digest-date", "2026-12-28", cwd=tmp_path)

    assert done.returncode == 0
    digest = json.loads(done.stdout)  # the whole of stdout is one JSON document
    assert done.stdout.isascii() and done.stdout.rstrip().endswith(b"}")
    assert _problems(digest, SCHEMA) == []
    assert digest["schema_version"] == SCHEMA_VERSION == 1
    assert digest["total"] == 7 and digest["partial"] is False and digest["llm"] is None
    # The human summary went to standard error, and no file was written.
    assert b"Triaged 7 message(s)" in done.stderr and b"Wrote" not in done.stderr
    assert list(tmp_path.iterdir()) == []


def test_the_schema_lists_every_field_the_tool_writes(tmp_path: Path, samples_dir: Path) -> None:
    """A field that is added without being documented fails here."""
    mail = _mailbox(tmp_path / "mail", "one")
    (mail / "copy.eml").write_bytes((mail / "one.eml").read_bytes())  # a duplicate
    (mail / "big.eml").write_bytes(b"Subject: big\n\n" + b"x" * 5000)  # will be skipped
    digest = triage_path(mail, max_message_bytes=2000, digest_date=date(2026, 12, 28))
    digest["llm"] = dict.fromkeys(SCHEMA["properties"]["llm"]["properties"], 0)
    samples = triage_path(samples_dir, digest_date=date(2026, 12, 28))
    assert digest["duplicates"] and digest["skipped"] and digest["sections"]["due_dates"]

    documented = _documented_keys(SCHEMA)
    documented["counts"] = None  # its keys are category names
    for document in (digest, samples):
        actual = _actual_keys(document, SCHEMA)
        actual["counts"] = None
        assert _merge(actual, documented) == documented


def test_quiet_json_mode_prints_nothing_but_json(tmp_path: Path, samples_dir: Path) -> None:
    done = _cli("run", str(samples_dir), "--json", "-", "--quiet", cwd=tmp_path)
    assert done.returncode == 0 and done.stderr == b""
    assert json.loads(done.stdout)["total"] == 7


def test_json_on_standard_output_can_be_combined_with_files(tmp_path: Path, samples_dir: Path) -> None:
    done = _cli(
        "run", str(samples_dir), "--json", "-", "--out", "d.md", "--html", "d.html", cwd=tmp_path
    )
    assert done.returncode == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == ["d.html", "d.md"]
    assert json.loads(done.stdout)["total"] == 7
    assert b"Wrote d.md and d.html" in done.stderr


def test_non_ascii_mail_survives_any_console_encoding(tmp_path: Path) -> None:
    mail = tmp_path / "mail"
    mail.mkdir()
    (mail / "a.eml").write_bytes(
        "From: Zoë <zoe@example.com>\nSubject: Malmö – naïve café ☕\n"
        "Content-Type: text/plain; charset=utf-8\n\nHej!\n".encode()
    )
    done = _cli("run", str(mail), "--json", "-", cwd=tmp_path, env={"PYTHONIOENCODING": "ascii"})
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["messages"][0]["subject"] == "Malmö – naïve café ☕"


def test_the_file_and_standard_output_hold_the_same_digest(tmp_path: Path, samples_dir: Path) -> None:
    args = ["run", str(samples_dir), "--digest-date", "2026-12-28"]
    printed = json.loads(_cli(*args, "--json", "-", cwd=tmp_path).stdout)
    assert _cli(*args, "--out", "d.md", cwd=tmp_path).returncode == 0
    raw = (tmp_path / "d.json").read_bytes()
    assert b"\r" not in raw  # the file has "\n" line endings on every platform
    assert json.loads(raw) == printed


# --- exit codes ---------------------------------------------------------------------


def test_exit_code_0_for_a_complete_result(tmp_path: Path) -> None:
    done = _cli("run", str(_mailbox(tmp_path / "mail", "one")), "--json", "-", cwd=tmp_path)
    assert done.returncode == 0 and json.loads(done.stdout)["partial"] is False


@pytest.mark.parametrize(
    "args",
    [
        ["run"],  # no path
        ["run", "MAIL", "--no-such-option"],
        ["run", "missing-folder", "--json", "-"],
        ["run", "MAIL", "--json", "-", "--no-json"],
        ["run", "MAIL", "--json", "-", "--rules", "missing.toml"],
        ["run", "MAIL", "--json", "-", "--date", "2026-12-28", "--since", "2026-12-01"],
        ["run", "MAIL", "--llm-base-url", "http://127.0.0.1:9"],  # without --llm
    ],
)
def test_exit_code_2_for_bad_usage_and_nothing_on_standard_output(
    tmp_path: Path, args: list[str]
) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    done = _cli(*[str(mail) if a == "MAIL" else a for a in args], cwd=tmp_path)
    assert done.returncode == 2
    assert done.stdout == b""
    assert b"error" in done.stderr and b"Traceback" not in done.stderr


def test_exit_code_1_when_there_is_nothing_to_triage(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    done = _cli("run", str(empty), "--json", "-", cwd=tmp_path)
    assert (done.returncode, done.stdout) == (1, b"")
    assert b"inbox-triage: error: no messages found" in done.stderr

    mail = _mailbox(tmp_path / "mail", "one")
    done = _cli("run", str(mail), "--json", "-", "--since", "2027-06-01", cwd=tmp_path)
    assert (done.returncode, done.stdout) == (1, b"")


def test_exit_code_3_for_a_partial_result_that_is_still_valid_json(tmp_path: Path) -> None:
    mail = _mailbox(tmp_path / "mail", "one", "two")
    (mail / "big.eml").write_bytes(b"Subject: big\n\n" + b"x" * 5000)
    done = _cli("run", str(mail), "--json", "-", "--max-message-bytes", "2000", cwd=tmp_path)

    assert done.returncode == 3
    digest = json.loads(done.stdout)
    assert _problems(digest, SCHEMA) == []
    assert digest["partial"] is True and digest["total"] == 2
    assert [entry["source"] for entry in digest["skipped"]] == [(mail / "big.eml").as_posix()]
    assert b"inbox-triage: warning: skipped" in done.stderr


def test_files_are_still_written_for_a_partial_result(tmp_path: Path) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    (mail / "big.eml").write_bytes(b"Subject: big\n\n" + b"x" * 5000)
    out = tmp_path / "d.md"
    assert main(["run", str(mail), "--out", str(out), "--max-message-bytes", "2000", "--quiet"]) == 3
    assert "## Skipped" in out.read_text(encoding="utf-8")
    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["partial"] is True


def test_the_reference_and_the_integration_page_list_the_same_exit_codes() -> None:
    for name in ("reference.md", "integration.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        section = text.split("## Exit codes", 1)[1].split("\n## ", 1)[0]
        assert re.findall(r"^\| (\d) \|", section, re.MULTILINE) == ["0", "1", "2", "3"], name


def test_the_example_in_the_integration_page_is_what_the_command_prints() -> None:
    page = (ROOT / "docs" / "integration.md").read_text(encoding="utf-8")
    command = re.search(r"^inbox-triage (run samples/07-vpn-certificate\.eml .*)$", page, re.M)
    assert command is not None
    (shown,) = re.findall(r"^```json\n(.*?)^```$", page, re.M | re.S)
    done = _cli(*command[1].split(), cwd=ROOT)
    assert done.returncode == 0
    assert done.stdout.decode("ascii").replace("\r\n", "\n") == shown
    assert _problems(json.loads(shown), SCHEMA) == []


def test_the_python_example_in_the_integration_page_runs(
    samples_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    page = (ROOT / "docs" / "integration.md").read_text(encoding="utf-8")
    examples = re.findall(r"^```python\n(.*?)^```$", page, re.M | re.S)
    (example,) = [text for text in examples if "triage_path" in text]
    monkeypatch.chdir(samples_dir.parent)
    exec(compile(example, "integration.md", "exec"), {})
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 7 and lines[0].startswith("100 urgent ")


# --- sections -------------------------------------------------------------------------


def test_sections_point_at_the_messages_they_came_from(samples_dir: Path) -> None:
    digest = triage_path(samples_dir, digest_date=date(2026, 12, 28))
    messages, sections = digest["messages"], digest["sections"]

    assert sections["summary"] == [{"category": k, "count": v} for k, v in digest["counts"].items()]
    assert sections["top_priorities"] == [0, 1, 2, 3, 4]
    assert [messages[i]["priority"] for i in sections["top_priorities"]] == [100, 70, 65, 55, 40]
    for entry in sections["due_dates"]:
        due = {key: value for key, value in entry.items() if key != "message"}
        assert due in messages[entry["message"]]["due"]
    dates = [d["date"] for d in sections["due_dates"]]
    assert dates == sorted(dates) and dates[:2] == ["2026-12-28", "2026-12-30"]
    for entry in sections["action_items"]:
        assert entry["text"] in messages[entry["message"]]["action_items"]
    assert len(sections["action_items"]) == sum(len(m["action_items"]) for m in messages)
    listed = [i for group in sections["by_category"] for i in group["messages"]]
    assert sorted(listed) == list(range(len(messages)))
    for group in sections["by_category"]:
        assert {messages[i]["category"] for i in group["messages"]} == {group["category"]}


# --- the Python entry point ------------------------------------------------------------


def test_triage_path_returns_what_the_command_prints(tmp_path: Path, samples_dir: Path) -> None:
    assert inbox_triage.triage_path is triage_path and "triage_path" in inbox_triage.__all__
    digest = triage_path(samples_dir, digest_date=date(2026, 12, 28))
    done = _cli("run", str(samples_dir), "--json", "-", "--digest-date", "2026-12-28", cwd=tmp_path)
    assert digest == json.loads(done.stdout)
    assert _problems(digest, SCHEMA) == []
    assert list(tmp_path.iterdir()) == []


def test_triage_path_reports_problems_the_documented_way(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        triage_path(tmp_path / "missing")
    bad_rules = tmp_path / "rules.toml"
    bad_rules.write_text("[setings]\n", encoding="utf-8")
    mail = _mailbox(tmp_path / "mail", "one")
    with pytest.raises(RuleConfigError):
        triage_path(mail, rules=bad_rules)

    empty = tmp_path / "empty"
    empty.mkdir()
    assert triage_path(empty)["total"] == 0
    assert _problems(triage_path(empty), SCHEMA) == []

    (mail / "big.eml").write_bytes(b"Subject: big\n\n" + b"x" * 5000)
    digest = triage_path(str(mail), max_message_bytes=2000)
    assert digest["partial"] is True and len(digest["skipped"]) == 1 and digest["total"] == 1


def test_triage_path_takes_rules_and_a_classifier(tmp_path: Path) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[settings]\ndefault_category = "other"\n\n[[rules]]\nname = "r"\ncategory = "reports"\n'
        '[rules.match]\nbody_contains = "report"\n',
        encoding="utf-8",
    )
    assert triage_path(mail, rules=rules)["counts"] == {"reports": 1}

    class Always:
        def classify(self, email: Any) -> Any:
            return RuleClassifier().classify(make_email(subject="URGENT outage"))

    assert triage_path(mail, classifier=Always())["counts"] == {"urgent": 1}


# --- Windows line endings ---------------------------------------------------------------


def test_mail_with_windows_line_endings_gives_the_same_digest(tmp_path: Path) -> None:
    unix = triage_path(_mailbox(tmp_path / "mail", "one", "two"), digest_date=date(2026, 12, 28))
    windows = triage_path(
        _mailbox(tmp_path / "mail", "one", "two", line_ending=b"\r\n"), digest_date=date(2026, 12, 28)
    )
    assert windows == unix
    assert unix["messages"][0]["action_items"] == ["Could you send the report by 30 December 2026?"]
    assert "\r" not in json.dumps(windows)


def test_a_rules_file_with_windows_line_endings_and_a_bom_is_read(tmp_path: Path) -> None:
    default = (ROOT / "src" / "inbox_triage" / "default_rules.toml").read_bytes()
    rules = tmp_path / "rules.toml"
    rules.write_bytes(b"\xef\xbb\xbf" + default.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    mail = _mailbox(tmp_path / "mail", "one")
    assert triage_path(mail, rules=rules) == triage_path(mail)


# --- rule fixes from the misfiled messages ----------------------------------------------


@pytest.mark.parametrize(
    "sentence",
    [
        "You do not need to do anything.",
        "No need to reply!",
        "You don't need to send anything back.",
        "It need not be perfect.",
    ],
)
def test_a_sentence_that_says_nothing_is_needed_is_not_an_action_item(sentence: str) -> None:
    assert extract_action_items(sentence) == []


def test_a_real_request_next_to_a_negated_one_is_still_found() -> None:
    assert extract_action_items("You don't need to print it, but please sign page 2.") == [
        "You don't need to print it, but please sign page 2."
    ]
    assert extract_action_items("The server needs to be patched.") == ["The server needs to be patched."]
    assert extract_action_items("We need an answer today.") == ["We need an answer today."]


BOTTOM_POSTED = (
    "On Mon, 21 Dec 2026 at 09:00, Dana Kim wrote:\n"
    "> Can you meet on Tuesday?\n"
    "> Please bring the old contract.\n"
    "\n"
    "Tuesday works. Please send me the new draft by 30 December 2026.\n"
)


def test_a_reply_written_under_the_quote_is_still_read() -> None:
    assert clean_body(BOTTOM_POSTED) == "Tuesday works. Please send me the new draft by 30 December 2026."
    assert extract_action_items(BOTTOM_POSTED) == [
        "Please send me the new draft by 30 December 2026."
    ]
    (due,) = extract_due_dates(clean_body(BOTTOM_POSTED), reference=date(2026, 12, 21))
    assert due.date == date(2026, 12, 30)


def test_an_unmarked_quote_after_a_reply_header_is_still_dropped() -> None:
    body = "Thanks!\n\nOn Mon, 21 Dec 2026 at 09:00, Dana Kim wrote:\nPlease send the file.\n"
    assert clean_body(body) == "Thanks!"
    assert extract_action_items(body) == []


def test_rules_do_not_read_a_quoted_earlier_message() -> None:
    reply = make_email(
        subject="Re: book recommendation",
        body=(
            "I finished it last night and loved the ending. Thanks for the tip!\n\n"
            "On Sun, 20 Dec 2026 at 19:40, Alex Rivera wrote:\n"
            "> This is urgent: could you lend me the other one when you are done?\n"
            "> Unsubscribe from my book club newsletter if it is too much.\n"
        ),
    )
    result = RuleClassifier().classify(reply)
    assert result.category == "personal"
    assert result.reasons == ["no rule matched; default category 'personal'"]

    outlook = make_email(
        subject="RE: lunch",
        body="Sounds good.\n\n-----Original Message-----\nFrom: Dana\n\nPlease confirm ASAP, it is urgent.\n",
    )
    assert RuleClassifier().classify(outlook).category == "personal"


def test_rules_still_read_the_senders_own_words_in_a_reply() -> None:
    reply = make_email(
        subject="Re: deploy",
        body="This is urgent, please confirm today.\n\nOn Sun, 20 Dec 2026, Sam wrote:\n> ok\n",
    )
    assert RuleClassifier().classify(reply).category == "urgent"


def test_rules_read_a_forwarded_message_whole() -> None:
    forward = make_email(
        subject="FW: outage",
        body="FYI\n\n-----Original Message-----\nFrom: Ops\n\nThere is an outage, call me immediately.\n",
    )
    assert "urgent-body (+2 urgent)" in RuleClassifier().classify(forward).reasons


def test_text_under_a_signature_line_still_counts_for_rules() -> None:
    body = "This week: five tips.\n\n--\nYou can unsubscribe at any time.\n"
    assert strip_quoted(body) == body.strip()
    assert RuleClassifier().classify(make_email(subject="Tips", body=body)).category == "newsletter"


# --- the Claude address ---------------------------------------------------------------


def test_the_address_comes_from_the_option_then_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert resolve_base_url() is None and resolve_base_url("  ") is None
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:8001")
    assert resolve_base_url() == "http://127.0.0.1:8001"
    assert resolve_base_url("http://127.0.0.1:8002/") == "http://127.0.0.1:8002/"


@pytest.mark.parametrize(
    "value",
    ["gateway.local:8080", "ftp://secret-host/x", "http://", "http://secret-host:port", "secret-host"],
)
def test_an_unusable_address_is_refused_without_repeating_it(value: str) -> None:
    with pytest.raises(LLMConfigError) as caught:
        resolve_base_url(value)
    assert "secret-host" not in str(caught.value) and "gateway.local" not in str(caught.value)
    assert "--llm-base-url is not an address" in str(caught.value)


def test_an_address_is_shown_without_its_password() -> None:
    assert describe_base_url("https://user:hunter2@gw.example.com:8443/api?token=abc#x") == (
        "https://gw.example.com:8443/api"
    )
    assert describe_base_url("http://[::1]:8080") == "http://[::1]:8080"
    assert describe_base_url(None) == "the default Anthropic address"


def test_plain_http_is_flagged_only_when_it_leaves_this_machine() -> None:
    assert is_plain_http_to_another_machine("http://gateway.example.com")
    for local in ("http://127.0.0.1:8080", "http://localhost:1", "http://[::1]:2", "https://gw.example.com", None):
        assert not is_plain_http_to_another_machine(local)


class _FakeMessages:
    def create(self, **kwargs: Any) -> Any:
        raise RuntimeError(f"cannot reach the server with key {FAKE_KEY}")


def _fake_sdk(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Put a stand-in ``anthropic`` module in place; return what clients were built with."""
    created: list[dict[str, Any]] = []

    def build(**kwargs: Any) -> Any:
        created.append(kwargs)
        return types.SimpleNamespace(messages=_FakeMessages())

    fake = types.ModuleType("anthropic")
    fake.Anthropic = build  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    return created


def test_the_run_says_where_mail_is_sent_and_never_shows_a_password_or_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    created = _fake_sdk(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    mail = _mailbox(tmp_path / "mail", "one")
    address = "http://user:hunter2@gateway.example.com:8080/base"

    code = main(["run", str(mail), "--json", "-", "--llm", "--llm-base-url", address])

    assert code == 0  # the rules answered instead; the result is complete
    assert created == [{"api_key": FAKE_KEY, "base_url": address}]
    captured = capsys.readouterr()
    digest = json.loads(captured.out)
    assert digest["llm"] == {
        "model": "claude-sonnet-5-6",
        "base_url": "http://gateway.example.com:8080/base",
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "fallbacks": 1,
    }
    assert "note: --llm sends mail content to http://gateway.example.com:8080/base" in captured.err
    assert "plain http to another machine" in captured.err
    assert "llm call failed (RuntimeError); used fallback classifier" in (
        digest["messages"][0]["reasons"]
    )
    for text in (captured.out, captured.err):
        assert FAKE_KEY not in text and "hunter2" not in text


def test_a_bad_address_stops_the_run_before_anything_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    created = _fake_sdk(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "user:hunter2@gateway")
    mail = _mailbox(tmp_path / "mail", "one")
    assert main(["run", str(mail), "--json", "-", "--llm"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and created == []
    assert "ANTHROPIC_BASE_URL is not an address" in captured.err
    assert "hunter2" not in captured.err and FAKE_KEY not in captured.err


# --- the real SDK against a local stub server ----------------------------------------------


@pytest.fixture
def real_sdk(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The real ``anthropic`` package, with every way out of this machine closed."""
    sdk = pytest.importorskip("anthropic")
    for name in list(os.environ):
        if name.upper().endswith("_PROXY"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    return sdk


@pytest.fixture
def connections(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Record the address of every outgoing connection, and refuse non-local ones."""
    seen: list[Any] = []
    connect = socket.socket.connect

    def recording(self: socket.socket, address: Any) -> Any:
        seen.append(address)
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"a test tried to connect to {address!r}")
        return connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", recording)
    return seen


def _llm_run(mail: Path, *extra: str) -> int:
    return main(["run", str(mail), "--json", "-", "--llm", *extra])


def test_the_sdk_sends_messages_api_requests_to_the_configured_address(
    tmp_path: Path, real_sdk: Any, connections: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    with stub_api() as stub:
        code = _llm_run(mail, "--llm-base-url", stub.url)
        (request,) = stub.requests
        keys = stub.keys_received()

    assert code == 0
    assert request["path"] == "/v1/messages"
    assert "anthropic-version" in request["headers"]
    assert keys == {FAKE_KEY}
    body = request["body"]
    assert body["model"] == "claude-sonnet-5-6" and body["max_tokens"] > 0
    assert body["messages"][0]["role"] == "user" and "Subject: one" in body["messages"][0]["content"]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "stream" not in body or body["stream"] is False

    captured = capsys.readouterr()
    digest = json.loads(captured.out)
    assert _problems(digest, SCHEMA) == []
    (message,) = digest["messages"]
    assert (message["category"], message["priority"], message["classified_by"]) == ("urgent", 91, "llm")
    assert message["reasons"][0] == "llm (claude-sonnet-5-6): stub says so"
    assert digest["llm"] == {
        "model": "claude-sonnet-5-6",
        "base_url": stub.url,
        "calls": 1,
        "input_tokens": 120,
        "output_tokens": 30,
        "fallbacks": 0,
    }
    assert f"note: --llm sends mail content to {stub.url}" in captured.err
    assert "plain http" not in captured.err  # the stub is on this machine
    assert FAKE_KEY not in captured.out + captured.err
    # Every connection of the run went to the stub and nowhere else.
    assert connections and {address[:2] for address in connections} == {("127.0.0.1", stub.port)}


def test_the_environment_variable_sets_the_address_and_the_option_wins(
    tmp_path: Path,
    real_sdk: Any,
    connections: list[Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    with stub_api() as from_environment, stub_api() as from_option:
        monkeypatch.setenv("ANTHROPIC_BASE_URL", from_environment.url)
        assert _llm_run(mail) == 0
        assert len(from_environment.requests) == 1 and from_option.requests == []
        assert json.loads(capsys.readouterr().out)["llm"]["base_url"] == from_environment.url

        assert _llm_run(mail, "--llm-base-url", from_option.url) == 0
        assert len(from_environment.requests) == 1 and len(from_option.requests) == 1
        assert from_option.keys_received() == {FAKE_KEY}
        assert json.loads(capsys.readouterr().out)["llm"]["base_url"] == from_option.url


def test_a_redirect_is_not_followed_so_nothing_reaches_another_address(
    tmp_path: Path, real_sdk: Any, connections: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    with stub_api() as elsewhere:
        with stub_api(redirect_to=f"http://localhost:{elsewhere.port}/v1/messages") as configured:
            code = _llm_run(mail, "--llm-base-url", configured.url)
            assert configured.requests
        assert elsewhere.requests == []  # neither the key nor the mail was passed on

    assert code == 0
    digest = json.loads(capsys.readouterr().out)
    (message,) = digest["messages"]
    assert message["classified_by"] == "rules"
    assert any(reason.endswith("used fallback classifier") for reason in message["reasons"])
    assert digest["llm"]["calls"] == 0 and digest["llm"]["fallbacks"] == 1


def test_a_rejected_key_falls_back_to_the_rules_and_is_never_printed(
    tmp_path: Path, real_sdk: Any, connections: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    mail = _mailbox(tmp_path / "mail", "one")
    out = tmp_path / "d.md"
    with stub_api(status=401) as stub:
        code = main(
            ["run", str(mail), "--out", str(out), "--html", str(tmp_path / "d.html"),
             "--llm", "--llm-base-url", stub.url]
        )  # fmt: skip
        assert stub.keys_received() == {FAKE_KEY}

    assert code == 0
    captured = capsys.readouterr()
    digest = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert "llm call failed (AuthenticationError); used fallback classifier" in (
        digest["messages"][0]["reasons"]
    )
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.glob("d.*"))
    assert FAKE_KEY not in captured.out + captured.err + written
