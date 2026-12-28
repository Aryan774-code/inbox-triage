from __future__ import annotations

import mailbox
from pathlib import Path

import pytest

from inbox_triage.parser import html_to_text, load_path, parse_bytes


def test_parses_headers_and_plain_body(samples_dir: Path) -> None:
    (email,) = load_path(samples_dir / "01-urgent-outage.eml")
    assert email.subject == "URGENT: checkout API returning 500s in production"
    assert email.sender_name == "Priya Nair"
    assert email.sender_address == "priya.nair@ops.example.com"
    assert email.recipients == ("alex.rivera@example.com",)
    assert email.date is not None and email.date.isoformat() == "2026-12-28T08:12:00+00:00"
    assert "roll back yesterday's deploy" in email.body
    assert email.id == "<sample-0001@mail.example.com>"


def test_attachment_names_are_listed(samples_dir: Path) -> None:
    (email,) = load_path(samples_dir / "03-invoice.eml")
    assert email.attachments == ("invoice-INV-2041.pdf",)
    assert "Amount due: EUR 1,284.50" in email.body


def test_headers_are_lowercased(samples_dir: Path) -> None:
    (email,) = load_path(samples_dir / "04-newsletter.eml")
    assert "list-unsubscribe" in email.headers


def test_html_only_message_is_converted_to_text() -> None:
    raw = (
        b"From: Web Shop <shop@example.com>\r\n"
        b"Subject: Order shipped\r\n"
        b"MIME-Version: 1.0\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n"
        b"\r\n"
        b"<html><head><style>p{color:red}</style></head>"
        b"<body><p>Your order <b>#1234</b> has shipped.</p><p>Thanks &amp; regards</p></body></html>\r\n"
    )
    email = parse_bytes(raw, source="inline")
    assert email.body == "Your order #1234 has shipped.\n\nThanks & regards"
    assert email.date is None
    assert email.id == "inline"


def test_html_to_text_drops_scripts() -> None:
    assert html_to_text("<script>alert(1)</script><div>Hi<br>there</div>") == "Hi\nthere"


def test_missing_subject_and_bad_date_do_not_crash() -> None:
    email = parse_bytes(b"From: x@example.com\nDate: not a date\n\nbody\n", source="s")
    assert email.subject == "(no subject)"
    assert email.date is None
    assert email.body == "body"


def test_directory_is_scanned_in_name_order(samples_dir: Path) -> None:
    emails = load_path(samples_dir)
    assert len(emails) == 7
    assert emails[0].subject.startswith("URGENT")


def test_mbox_archive_is_read(samples_dir: Path, tmp_path: Path) -> None:
    archive = tmp_path / "inbox.mbox"
    box = mailbox.mbox(str(archive))
    for eml in sorted(samples_dir.glob("*.eml"))[:3]:
        box.add(eml.read_bytes())
    box.close()

    emails = load_path(archive)
    assert [e.sender_address for e in emails] == [
        "priya.nair@ops.example.com",
        "tomas.lindqvist@example.com",
        "billing@brightleaf-supplies.example.com",
    ]
    assert emails[1].source.endswith("#2")


def test_mbox_without_suffix_is_detected(samples_dir: Path, tmp_path: Path) -> None:
    archive = tmp_path / "Archive"
    box = mailbox.mbox(str(archive))
    box.add((samples_dir / "06-personal.eml").read_bytes())
    box.close()
    assert [e.subject for e in load_path(archive)] == ["Dinner on Saturday?"]


def test_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_path(tmp_path / "nope.eml")
