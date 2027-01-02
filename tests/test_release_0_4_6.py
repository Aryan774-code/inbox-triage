"""Regression tests for the fixes of 0.4.6: mail that was missed without a warning."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from inbox_triage import triage_path
from inbox_triage.cli import main
from inbox_triage.extract import clean_body, extract_action_items, is_forward
from inbox_triage.parser import MboxFormatError, is_stored_mail, load_maildir, load_mbox, load_path

BOM = b"\xef\xbb\xbf"
SEPARATOR = "From bob@example.com Mon Dec 28 09:00:00 2026\n"


def message(subject: str) -> str:
    return f"From: bob@example.com\nSubject: {subject}\nDate: Mon, 28 Dec 2026 09:00:00 +0000\n\ntext\n"


def mbox(*subjects: str) -> str:
    return "".join(f"{SEPARATOR}{message(subject)}\n" for subject in subjects)


def write(path: Path, text: str, start: bytes = b"", newline: str = "\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(start + text.replace("\n", newline).encode())
    return path


def loaded(path: Path) -> tuple[list[str], list[tuple[str, type[Exception]]]]:
    """Return the subjects read from ``path``, and what was reported."""
    errors: list[tuple[str, type[Exception]]] = []
    emails = load_path(path, lambda source, exc: errors.append((source, type(exc))))
    return [email.subject for email in emails], errors


# --- byte order mark ------------------------------------------------------------------


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("name", ["a.mbox", "a.mbx", "Inbox"])
def test_a_byte_order_mark_does_not_hide_the_first_message(
    tmp_path: Path, name: str, newline: str
) -> None:
    path = write(tmp_path / name, mbox("one", "two"), BOM, newline)
    assert loaded(path) == (["one", "two"], [])
    assert loaded(tmp_path) == (["one", "two"], [])
    assert is_stored_mail(path)


def test_joined_mbox_files_with_byte_order_marks(tmp_path: Path) -> None:
    joined = BOM + mbox("one").encode() + BOM + mbox("two", "three").encode()
    (tmp_path / "a.mbox").write_bytes(joined)
    assert loaded(tmp_path) == (["one", "two", "three"], [])


def test_a_lone_byte_order_mark_is_an_empty_file(tmp_path: Path) -> None:
    assert loaded(write(tmp_path / "a.mbox", "", BOM)) == ([], [])


# --- text that belongs to no message ----------------------------------------------------


@pytest.mark.parametrize("name", ["one.mbox", "one.MBX"])
def test_a_file_that_is_no_mbox_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    mail = tmp_path / "mail"
    path = write(mail / name, message("lost"))
    write(mail / "good.eml", message("good"))
    assert main(["run", str(mail), "--json", "-"]) == 3
    output = capsys.readouterr()
    assert f"warning: skipped {path.as_posix()}: MboxFormatError: not an mbox file" in output.err
    digest = json.loads(output.out)
    assert [m["subject"] for m in digest["messages"]] == ["good"]
    assert digest["partial"] is True
    assert [entry["source"] for entry in digest["skipped"]] == [path.as_posix()]
    # On its own there is nothing to write a digest about.
    assert main(["run", str(path), "--json", "-"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "MboxFormatError" in output.err and "no messages found" in output.err


def test_text_above_the_first_message_is_reported_and_the_rest_is_read(tmp_path: Path) -> None:
    path = write(tmp_path / "a.mbox", message("lost") + "\n" + mbox("one", "two"))
    assert loaded(path) == (["one", "two"], [(path.as_posix(), MboxFormatError)])
    with pytest.raises(MboxFormatError, match="above the first"):
        load_mbox(path)


@pytest.mark.parametrize("text", ["", "\n", "\n\n\n", mbox("one"), "\n\n" + mbox("one")])
def test_empty_files_and_ordinary_ones_are_not_reported(tmp_path: Path, text: str) -> None:
    write(tmp_path / "good.eml", message("good"))
    write(tmp_path / "a.mbox", text)
    out = tmp_path / "out" / "digest.md"
    assert main(["run", str(tmp_path), "--out", str(out), "--quiet"]) == 0
    assert "Skipped" not in out.read_text("utf-8")


# --- the heading of Yahoo Mail ------------------------------------------------------------

HEADING = (
    "   ----- Forwarded message ----- From: Bob <bob@example.com>To: Dana <dana@example.com>"
    "Sent: Monday, December 28, 2026 at 08:00:00 AM GMTSubject: form\n"
)
ASK = "Please send the form by tomorrow."


@pytest.mark.parametrize(
    "heading",
    [
        HEADING,
        HEADING.replace("Forwarded message", "Original Message"),
        HEADING.replace("Forwarded message", "Weitergeleitete Nachricht").replace("From:", "Von:"),
    ],
    ids=["forwarded", "original", "german"],
)
def test_a_heading_in_one_line_ends_the_signature_above_it(heading: str) -> None:
    body = f"FYI\n-- \nDana\nPlease think before you print\n\n{heading} {ASK}\n-- \nBob\nPlease visit us"
    text = clean_body(body, forwarded=True)
    assert text.endswith(ASK) and text.startswith("FYI\n")
    assert "print" not in text and "visit" not in text
    assert any(item.endswith(ASK) for item in extract_action_items(body, forwarded=True))


def test_the_action_item_below_such_a_heading_is_shown_without_it() -> None:
    long_heading = HEADING.replace("To: Dana", "To: " + "Ann <ann@example.com>, " * 10 + "Dana")
    assert extract_action_items(f"FYI\n{long_heading} {ASK}", forwarded=True) == [ASK]


def test_a_forward_from_yahoo_with_an_edited_subject() -> None:
    body = f"FYI\n-- \nDana\n\n{HEADING} {ASK}"
    assert is_forward("For you", body) and is_forward("For you", body, reply=False)
    # In the quote of a reply it is a quote, and in a sentence it is no heading.
    quoted = "".join(f"> {line}\n" for line in f"{HEADING} {ASK}".splitlines())
    assert not is_forward("Re: form", f"Thanks\n\nOn 28 Dec 2026, Dana wrote:\n{quoted}")
    assert not is_forward("x", "--- Forwarded message --- is what the line says.\nFrom: here")


def test_a_signature_without_a_heading_below_it_is_still_dropped() -> None:
    for below in ("Please think before you print", "Forwarded message From: Bob", "- From: Bob"):
        assert clean_body(f"See the file.\n-- \nDana\n{below}", forwarded=True) == "See the file."


# --- folders that may not be read -----------------------------------------------------------


@pytest.fixture
def lock(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], None]:
    """Make listing a folder fail, on every system and for every user."""
    locked: set[Path] = set()
    iterdir = Path.iterdir

    def refuse(self: Path) -> Iterator[Path]:
        if self in locked:
            raise PermissionError(13, "Permission denied", str(self))
        return iterdir(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    return locked.add


def test_an_unreadable_input_folder_is_a_clear_error(
    tmp_path: Path, lock: Callable[[Path], None], capsys: pytest.CaptureFixture[str]
) -> None:
    mail = tmp_path / "mail"
    write(mail / "one.eml", message("one"))
    lock(mail)
    assert main(["run", str(mail), "--json", "-"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    warning, error = output.err.splitlines()
    assert warning.startswith(f"inbox-triage: warning: skipped {mail.as_posix()}: PermissionError: ")
    assert error == f"inbox-triage: error: no messages found in {mail}"
    digest = triage_path(mail)
    assert (digest["total"], digest["partial"]) == (0, True)
    with pytest.raises(PermissionError):
        load_path(mail)


def test_an_unreadable_subfolder_does_not_hide_the_rest(
    tmp_path: Path, lock: Callable[[Path], None]
) -> None:
    for name in ("a.eml", "b/b.eml", "c/c.eml", "c/d/d.eml", "e.eml"):
        write(tmp_path / name, message(name))
    lock(tmp_path / "b")
    lock(tmp_path / "c" / "d")
    subjects, errors = loaded(tmp_path)
    assert subjects == ["a.eml", "c/c.eml", "e.eml"]
    assert errors == [
        ((tmp_path / "b").as_posix(), PermissionError),
        ((tmp_path / "c" / "d").as_posix(), PermissionError),
    ]


@pytest.mark.parametrize(("locked", "rest"), [("cur", ["new", "sent"]), ("new", ["cur", "sent"])])
def test_one_unreadable_part_of_a_maildir_does_not_hide_the_other(
    tmp_path: Path, lock: Callable[[Path], None], locked: str, rest: list[str]
) -> None:
    for name, subject in (("cur/1", "cur"), ("new/2", "new"), (".Sent/cur/3", "sent")):
        write(tmp_path / name, message(subject))
    (tmp_path / ".Sent" / "new").mkdir()
    lock(tmp_path / locked)
    subjects, errors = loaded(tmp_path)
    assert sorted(subjects) == rest
    assert errors == [((tmp_path / locked).as_posix(), PermissionError)]
    with pytest.raises(PermissionError):
        load_maildir(tmp_path)


def test_a_maildir_that_may_be_entered_but_not_listed_is_still_read(
    tmp_path: Path, lock: Callable[[Path], None]
) -> None:
    write(tmp_path / "cur" / "1", message("one"))
    (tmp_path / "new").mkdir()
    lock(tmp_path)
    assert loaded(tmp_path) == (["one"], [(tmp_path.as_posix(), PermissionError)])


@pytest.mark.skipif(
    os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="needs file permissions that bind this user",
)
@pytest.mark.parametrize("mode", [0o000, 0o400], ids=["closed", "names-only"])
@pytest.mark.parametrize("folder", ["mail", "mail/sub", "mail/sub/deeper"])
def test_real_permissions(tmp_path: Path, folder: str, mode: int) -> None:
    """The input is ``mail/sub``, with the lock above it, on it and below it."""
    write(tmp_path / "mail" / "sub" / "one.eml", message("one"))
    write(tmp_path / "mail" / "sub" / "deeper" / "two.eml", message("two"))
    (tmp_path / folder).chmod(mode)
    try:
        subjects, errors = loaded(tmp_path / "mail" / "sub")
    finally:
        (tmp_path / folder).chmod(0o700)
    assert subjects == (["one"] if folder.endswith("deeper") else [])
    reported = "mail/sub" if folder == "mail" else folder
    assert errors == [((tmp_path / reported).as_posix(), PermissionError)]


def test_a_path_that_is_not_there_is_still_bad_usage(tmp_path: Path) -> None:
    assert main(["run", str(tmp_path / "nowhere")]) == 2
    write(tmp_path / "file.eml", message("x"))
    assert main(["run", str(tmp_path / "file.eml" / "below")]) == 2
    with pytest.raises(FileNotFoundError):
        load_path(tmp_path / "nowhere", lambda source, exc: None)


def test_maildir_sources_are_named_without_their_flags(tmp_path: Path) -> None:
    write(tmp_path / "new" / "1.host", message("new"))
    (tmp_path / "cur").mkdir()
    (tmp_path / "cur" / "folder").mkdir()
    if os.name != "nt":  # a file name cannot hold a colon there
        write(tmp_path / "cur" / "2.host:2,S", message("read"))
    sources = [email.source for email in load_path(tmp_path)]
    expected = ["1.host"] if os.name == "nt" else ["1.host", "2.host"]
    assert sources == [f"{tmp_path.as_posix()}#{name}" for name in expected]
