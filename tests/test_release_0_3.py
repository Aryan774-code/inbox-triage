"""Regression tests for the problems found in the review before 0.3.0."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from inbox_triage.cli import main
from inbox_triage.rules import RuleConfigError, parse_rules


def _write(folder: Path, name: str, date: str, body: str = "Hello.") -> None:
    (folder / name).write_bytes(
        f"From: Sam <sam@example.com>\nSubject: {name}\nDate: {date}\n"
        f"Message-ID: <{name}@mail.example.com>\n\n{body}\n".encode()
    )


def _subjects(path: Path) -> list[str]:
    return sorted(m["subject"] for m in json.loads(path.read_text(encoding="utf-8"))["messages"])


# --- "--until 20261228" meant midnight, not the whole day -------------------------


@pytest.mark.parametrize("until", ["2026-12-28", "20261228"])
def test_until_includes_the_whole_day_however_the_date_is_written(
    tmp_path: Path, until: str
) -> None:
    inbox = tmp_path / "in"
    inbox.mkdir()
    _write(inbox, "morning.eml", "Mon, 28 Dec 2026 08:00:00 +0000")
    _write(inbox, "evening.eml", "Mon, 28 Dec 2026 21:00:00 +0000")
    _write(inbox, "next-day.eml", "Tue, 29 Dec 2026 08:00:00 +0000")
    out = tmp_path / "o.md"
    assert main(["run", str(inbox), "--out", str(out), "--until", until, "--quiet"]) == 0
    assert _subjects(tmp_path / "o.json") == ["evening.eml", "morning.eml"]


def test_since_still_takes_a_time(tmp_path: Path) -> None:
    inbox = tmp_path / "in"
    inbox.mkdir()
    _write(inbox, "morning.eml", "Mon, 28 Dec 2026 08:00:00 +0000")
    _write(inbox, "evening.eml", "Mon, 28 Dec 2026 21:00:00 +0000")
    out = tmp_path / "o.md"
    args = ["run", str(inbox), "--out", str(out), "--since", "2026-12-28T12:00", "--quiet"]
    assert main(args) == 0
    assert _subjects(tmp_path / "o.json") == ["evening.eml"]


# --- a misspelt key in a rules file was ignored without a word --------------------

_RULE = {"name": "a", "category": "urgent", "match": {"subject_contains": "x"}}


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"rules": [{**_RULE, "wieght": 9}]}, "rule 'a': unknown key 'wieght'"),
        ({"settings": {"base_priorty": 1}}, "[settings]: unknown key 'base_priorty'"),
        ({"setings": {"base_priority": 1}}, "unknown table or key 'setings'"),
        ({"rules": [{**_RULE, "matches": {}}]}, "rule 'a': unknown key 'matches'"),
    ],
)
def test_an_unknown_key_in_a_rules_file_is_an_error(data: dict[str, object], expected: str) -> None:
    with pytest.raises(RuleConfigError) as error:
        parse_rules(data)
    assert expected in str(error.value)
    assert "allowed:" in str(error.value)


def test_a_misspelt_key_is_reported_on_the_command_line(
    tmp_path: Path, samples_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[[rules]]\nname = "a"\ncategory = "urgent"\nwieght = 9\n'
        '[rules.match]\nsubject_contains = "x"\n',
        encoding="utf-8",
    )
    code = main(["run", str(samples_dir), "--out", str(tmp_path / "o.md"), "--rules", str(rules)])
    assert code == 2
    assert "invalid rules file: rule 'a': unknown key 'wieght'" in capsys.readouterr().err
    assert not (tmp_path / "o.md").exists()


# --- the digest date could not be chosen without also filtering -------------------


def test_digest_date_sets_the_day_due_dates_are_compared_with(
    tmp_path: Path, samples_dir: Path
) -> None:
    out = tmp_path / "o.md"
    args = ["run", str(samples_dir), "--out", str(out), "--digest-date", "2026-12-29", "--quiet"]
    assert main(args) == 0
    data = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert data["generated_on"] == "2026-12-29"
    assert data["total"] == 7  # nothing is filtered, unlike --date
    due = {m["subject"]: m["due"] for m in data["messages"] if m["due"]}
    assert due["Action required: renew your VPN certificate"][0]["days"] == 1
    assert out.read_text(encoding="utf-8").startswith("# Inbox digest - 2026-12-29\n")


def test_digest_date_wins_over_date_for_the_heading_only(tmp_path: Path, samples_dir: Path) -> None:
    out = tmp_path / "o.md"
    args = ["run", str(samples_dir), "--out", str(out), "--quiet"]
    assert main([*args, "--date", "2026-12-27", "--digest-date", "2026-12-30"]) == 0
    data = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert (data["generated_on"], data["total"]) == ("2026-12-30", 2)


# --- a message nested too deeply to parse ------------------------------------------


def test_a_message_nested_thousands_deep_is_skipped_not_fatal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inbox = tmp_path / "in"
    inbox.mkdir()
    _write(inbox, "fine.eml", "Mon, 28 Dec 2026 08:00:00 +0000")
    nested = b"".join(
        b"Content-Type: multipart/mixed; boundary=b%d\n\n--b%d\n" % (i, i) for i in range(3000)
    )
    (inbox / "deep.eml").write_bytes(b"From: sam@example.com\nSubject: deep\n" + nested + b"\nhi\n")
    code = main(["run", str(inbox), "--out", str(tmp_path / "o.md")])
    data = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    read = [m["subject"] for m in data["messages"]]
    skipped = [s["source"] for s in data["skipped"]]
    assert len(read) + len(skipped) == 2 and "fine.eml" in read
    assert code == (3 if skipped else 0)
    assert "Traceback" not in capsys.readouterr().err
