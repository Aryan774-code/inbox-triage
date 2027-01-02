"""Regression tests for the fixes of 0.4.5: mbox separators, output paths and dates of forwards."""

from __future__ import annotations

import mailbox
from pathlib import Path

import pytest

from inbox_triage.cli import main
from inbox_triage.parser import MessageTooLargeError, load_mbox, load_path

# --- mbox separators ------------------------------------------------------------------

SEPARATORS = {
    "unix": "From bob@example.com Mon Dec 28 09:00:00 2026",
    "one-digit-day": "From bob@example.com  Fri Jan  1 09:00:00 2027",
    "no-seconds": "From bob Mon Dec 28 09:00 2026",
    "zone": "From bob@example.com Mon Dec 28 09:00:00 CET 2026",
    "uucp": "From bob Mon Dec 28 09:00:00 2026 remote from example",
    "thunderbird": "From - Mon Dec 28 09:00:00 2026",
    "takeout": "From 1754823456789012345@xxx Mon Dec 28 09:00:00 +0000 2026",
    "daemon": "From MAILER-DAEMON Mon Dec 28 09:00:00 2026",
    "pipermail": "From bob at example.com  Mon Dec 28 09:00:00 2026",
    "eudora": "From ???@??? Mon Dec 28 09:00:00 2026",
    # These do not end with the usual date; the headers below them tell.
    "nothing": "From ",
    "dash": "From -",
    "address": "From bob@example.com",
    "mail-date": "From bob@example.com Mon, 28 Dec 2026 09:00:00 +0000",
    "iso-date": "From bob@example.com 2026-12-28T09:00:00Z",
    "german-date": "From bob@example.com Mo Dez 28 09:00:00 2026",
}
HEADERS = "From: Bob <bob@example.com>\nSubject: {}\nDate: Mon, 28 Dec 2026 09:00:00 +0000\n"


def write_mbox(folder: Path, text: str, newline: str = "\n") -> Path:
    path = folder / "box.mbox"
    path.write_bytes(text.replace("\n", newline).encode())
    return path


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("blank", ["\n", ""], ids=["blank-line", "no-blank-line"])
@pytest.mark.parametrize("separator", SEPARATORS.values(), ids=SEPARATORS.keys())
def test_every_kind_of_separator_starts_a_message(
    tmp_path: Path, separator: str, blank: str, newline: str
) -> None:
    text = "".join(
        f"{separator}\n{HEADERS.format(name)}\ntext {name}\n{blank}" for name in ("a", "b", "c")
    )
    emails = load_mbox(write_mbox(tmp_path, text, newline))
    assert [(e.subject, e.body) for e in emails] == [(n, f"text {n}") for n in ("a", "b", "c")]


@pytest.mark.parametrize(
    "line",
    [
        "From what I can see the contract is fine.\nIt is urgent, please sign it.",
        "From Monday 28 December 2026 we are open again.",
        "From 9:00 on Mon Dec 28 2026 the office is open.",
        "From Bob\n",
        "From our website:\nName: Jane\nSubject: Quote\n\nPlease call me.",
        "From what I heard:\nDate: Friday is fine.\nPlease confirm.",
        "From here\nFrom there",
        "From",
    ],
)
@pytest.mark.parametrize("before", ["Hi Ann,\n\n", "Hi Ann,\n"], ids=["blank-above", "text-above"])
def test_a_line_of_text_that_starts_with_from_does_not_split_a_message(
    tmp_path: Path, line: str, before: str
) -> None:
    text = f"{SEPARATORS['unix']}\n{HEADERS.format('Contract')}\n{before}{line}\n\n"
    emails = load_mbox(write_mbox(tmp_path, text + text.replace("Contract", "Lunch")))
    assert [e.subject for e in emails] == ["Contract", "Lunch"]
    assert [e.body for e in emails] == [f"{before}{line}".strip()] * 2


def test_messages_with_few_or_damaged_headers_are_still_split(tmp_path: Path) -> None:
    text = (
        "From bob\nSubject: one\n\n1\n"
        "From bob\nSubject: two\nTo: ann@example.net\nno colon here\n\n2\n"
        "From bob@example.com on Monday\nReceived: from a\n\tby b\nSubject: three\n\n3\n"
        "From bob@example.com on Monday\nMessage-ID: <4@example.com>"
    )
    emails = load_mbox(write_mbox(tmp_path, text))
    assert [e.subject for e in emails] == ["one", "two", "three", "(no subject)"]


def test_blank_lines_before_the_first_separator(tmp_path: Path) -> None:
    [email] = load_mbox(write_mbox(tmp_path, "\n\nFrom someone\nSubject: first\n\ntext\n"))
    assert (email.subject, email.body) == ("first", "text")


def test_escaped_lines_are_text_in_both_mbox_styles(tmp_path: Path) -> None:
    text = f"{SEPARATORS['unix']}\n{HEADERS.format('x')}\nHi\n\n>{SEPARATORS['unix']}\n>>From x\n\n"
    [email] = load_mbox(write_mbox(tmp_path, text))
    assert email.body == f"Hi\n\n{SEPARATORS['unix']}\n>From x"


def test_messages_are_the_ones_that_the_standard_library_finds(tmp_path: Path) -> None:
    path = tmp_path / "box.mbox"
    box = mailbox.mbox(str(path))
    for number in range(5):
        box.add(f"Subject: {number}\n\nHi\n\nFrom here on {number}\n\n\n".encode())
    box.close()
    emails = load_path(path)
    assert [e.source for e in emails] == [f"{path.as_posix()}#{n}" for n in range(1, 6)]
    assert [e.body for e in emails] == [f"Hi\n\nFrom here on {n}" for n in range(5)]


def test_the_size_limit_counts_one_message_of_an_mbox(tmp_path: Path) -> None:
    message = f"{HEADERS.format('x')}\nFrom here on.\n"
    path = write_mbox(tmp_path, f"{SEPARATORS['unix']}\n{message}\n" * 2)
    assert len(load_mbox(path, max_bytes=len(message))) == 2
    with pytest.raises(MessageTooLargeError, match="larger than the limit"):
        load_mbox(path, max_bytes=len(message) - 1)


def test_the_digest_counts_such_a_message_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = f"{SEPARATORS['unix']}\n{HEADERS.format('Contract')}\nHi,\n\nFrom my side it is urgent.\n"
    out = tmp_path / "digest.md"
    assert main(["run", str(write_mbox(tmp_path, text)), "--out", str(out)]) == 0
    assert "Triaged 1 message(s)" in capsys.readouterr().out
    assert "(no subject)" not in out.read_text("utf-8")


# --- outputs that would overwrite mail or the rules ---------------------------------------


@pytest.fixture
def mail_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    mail = tmp_path / "mail"
    for part in ("cur", "new", "tmp"):
        (mail / "Maildir" / part).mkdir(parents=True)
    message = f"{HEADERS.format('x')}\ntext\n"
    (mail / "one.eml").write_text(message)
    (mail / "Inbox").write_text(f"{SEPARATORS['unix']}\n{message}")
    (mail / "Old.2026").write_text(f"{SEPARATORS['unix']}\n{message}")
    (mail / "Maildir" / "cur" / "1.host").write_text(message)
    Path("rules.toml").write_text('[settings]\ndefault_category = "other"\n')
    return tmp_path


def contents(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("option", ["--out", "--json", "--html"])
@pytest.mark.parametrize(
    ("output", "reason"),
    [
        ("mail/Inbox", "over a mail file"),
        ("mail/Old.2026", "over a mail file"),
        ("mail/../mail/Inbox", "over a mail file"),
        ("mail/Maildir/cur/1.host", "over a mail file"),
        ("mail/Maildir/new/digest.md", "over a mail file"),  # it would become a message
        ("rules.toml", "over the rules file"),
        ("mail/../rules.toml", "over the rules file"),
    ],
)
def test_an_output_never_replaces_mail_or_the_rules(
    mail_folder: Path, capsys: pytest.CaptureFixture[str], option: str, output: str, reason: str
) -> None:
    before = contents(mail_folder)
    assert main(["run", "mail", "--rules", "rules.toml", option, output]) == 2
    assert capsys.readouterr().err == (
        f"inbox-triage: error: refusing to write a digest {reason}: {Path(output).as_posix()}\n"
    )
    assert contents(mail_folder) == before


def test_the_json_next_to_the_digest_is_checked_too(mail_folder: Path) -> None:
    Path("digest.json").write_text("[settings]\n")
    assert main(["run", "mail", "--rules", "digest.json", "--out", "digest.md"]) == 2
    assert Path("digest.json").read_text() == "[settings]\n"


def test_another_name_of_the_same_file_is_recognised(mail_folder: Path) -> None:
    try:
        Path("linked.md").hardlink_to("rules.toml")
        Path("box.md").symlink_to(Path("mail") / "Inbox")
    except OSError:
        pytest.skip("this computer does not allow links")
    before = contents(mail_folder)
    assert main(["run", "mail", "--rules", "rules.toml", "--out", "linked.md"]) == 2
    assert main(["run", "mail", "--out", "box.md"]) == 2
    assert contents(mail_folder) == before


def test_ordinary_outputs_are_still_written(mail_folder: Path) -> None:
    mail = contents(mail_folder / "mail")
    for output in ("digest.md", "digest.md", "mail/digest.md", "mail/Maildir/notes.md", "new/digest.md"):
        assert main(["run", "mail", "--rules", "rules.toml", "--out", output, "--quiet"]) == 0
        assert Path(output).read_text("utf-8").startswith("# Inbox digest")
    assert mail.items() <= contents(mail_folder / "mail").items()
