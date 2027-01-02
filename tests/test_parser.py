from __future__ import annotations

import mailbox
from pathlib import Path

import pytest

from inbox_triage.parser import _TextExtractor, html_to_text, load_path, parse_bytes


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


def _parse(headers: bytes, body: bytes = b"hello"):
    return parse_bytes(headers + b"\n\n" + body, source="s")


@pytest.mark.parametrize("charset", [b"idna", b'"a\0b"', b"no-such-charset"])
def test_unusable_charset_does_not_crash(charset: bytes) -> None:
    assert _parse(b"Content-Type: text/plain; charset=" + charset, b"plain text").body == "plain text"


@pytest.mark.parametrize("header", [b"", b"Content-Type: text/plain; charset=us-ascii"])
def test_undeclared_utf8_body_is_decoded(header: bytes) -> None:
    assert _parse(b"From: a@example.com\n" + header, "caf\u00e9".encode()).body == "caf\u00e9"


@pytest.mark.parametrize(
    "header",
    [
        b"Message-ID: <<abc>",  # these raise inside email.* on Python 3.11
        b"Date: Mon, 28 Dec 99999999999999 07:30:00 +0000",
        b"To: <",
        b"From: 1@",
        b"From: a:b@c.example <",
        b'From: "',
        b"From: \xe2\x80\xae9999,\t:Feb",
    ],
)
def test_malformed_headers_do_not_crash(header: bytes) -> None:
    email = _parse(b"Subject: ok\n" + header)
    assert (email.subject, email.body, email.date) == ("ok", "hello", None)


@pytest.mark.parametrize(
    ("value", "name", "address"),
    [
        (b"ceo@example.com <real@other.example>", "ceo@example.com", "real@other.example"),
        (b"Doe, Jane <jane@example.com>", "Doe, Jane", "jane@example.com"),
        (b"a@example.com, b@example.com", "", "a@example.com"),
        (b"jane@example.com (Jane Doe)", "Jane Doe", "jane@example.com"),
        (b"=?utf-8?q?J=C3=B6rg?= <j@example.com>", "J\u00f6rg", "j@example.com"),
        (b"=?nope?q?J=C3=B6rg?= <j@example.com>", "J\u00f6rg", "j@example.com"),
        (b'"A \\"B\\" C" <a@example.com>', 'A "B" C', "a@example.com"),
        (b"<@relay.example:a@example.com>", "", "a@example.com"),
        (b"root", "", "root"),
        (b"undisclosed-recipients:;", "", ""),
        (b"not an address", "not an address", ""),
    ],
)
def test_sender_parsing(value: bytes, name: str, address: str) -> None:
    email = _parse(b"From: " + value)
    assert (email.sender_name, email.sender_address) == (name, address)


def test_recipients_are_split_outside_quotes() -> None:
    email = _parse(b'To: "Doe, Bob" <Bob@example.com>, sam@example.com')
    assert email.recipients == ("bob@example.com", "sam@example.com")


def test_byte_order_mark_does_not_hide_the_first_header() -> None:
    assert _parse(b"\xef\xbb\xbfFrom: a@example.com").sender_address == "a@example.com"


def test_subject_of_only_control_characters_counts_as_missing() -> None:
    assert _parse(b"Subject: =?utf-8?q?=1B=E2=80=AE?=").subject == "(no subject)"


def test_message_that_is_itself_an_attachment() -> None:
    email = _parse(
        b"Content-Type: application/pdf\nContent-Disposition: attachment; filename=invoice.pdf"
    )
    assert email.attachments == ("invoice.pdf",)


def test_nested_attachments_are_found_and_text_parts_are_not_attachments() -> None:
    body = b"""--A
Content-Type: text/plain

hi
--A
Content-Type: multipart/mixed; boundary=B

--B
Content-Type: text/html

<p>hi</p>
--B
Content-Type: application/pdf; name=invoice.pdf

x
--B
Content-Type: message/rfc822

Subject: inner
Content-Type: application/zip; name=inner.zip

x
--B
Content-Type: text/plain

mailing list footer
--B--
--A--
"""
    email = _parse(b"Content-Type: multipart/alternative; boundary=A", body)
    assert email.body == "hi"
    assert email.attachments == ("invoice.pdf", "(unnamed attachment)")


def test_multipart_without_boundary_keeps_its_text() -> None:
    assert _parse(b"Content-Type: multipart/mixed").body == "hello"


def test_html_without_head_end_tag_keeps_the_body() -> None:
    assert html_to_text("<head><title>T</title><body><p>Hello</p>") == "Hello"


def test_html_table_cells_are_separated() -> None:
    assert html_to_text("<tr><td>Amount due</td><td>EUR 5</td></tr>") == "Amount due EUR 5"


def test_one_bad_message_does_not_stop_the_others(
    samples_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "inbox.mbox"
    box = mailbox.mbox(str(archive))
    for eml in sorted(samples_dir.glob("*.eml"))[:3]:
        box.add(eml.read_bytes())
    box.close()

    def fragile(raw: bytes, source: str):
        if source.endswith("#2"):
            raise ValueError("boom")
        return parse_bytes(raw, source)

    monkeypatch.setattr("inbox_triage.parser.parse_bytes", fragile)
    errors: list[tuple[str, str]] = []
    emails = load_path(tmp_path, lambda source, exc: errors.append((source, str(exc))))
    assert [e.source[-2:] for e in emails] == ["#1", "#3"]
    assert errors == [(f"{archive.as_posix()}#2", "boom")]
    with pytest.raises(ValueError, match="boom"):
        load_path(tmp_path)


def test_empty_mbox_has_no_messages(tmp_path: Path) -> None:
    (tmp_path / "empty.mbox").write_bytes(b"")
    assert load_path(tmp_path) == []


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("<p>The total\n  due is\r\nEUR 5.</p>", "The total due is EUR 5."),
        ("<p>one<br>\ntwo</p>\n<p>three</p>", "one\ntwo\n\nthree"),
        ("<table>\n<tr>\n<td>Amount due</td>\n<td>EUR 5</td>\n</tr>\n</table>", "Amount due EUR 5"),
        ("a<pre>one\n  two</pre>\nb\nc", "a\none\ntwo\nb c"),
        ("<section>one</section>\n<section>two</section>", "one\n\ntwo"),
        ("<dl><dt>Amount due</dt><dd>EUR 5</dd></dl>", "Amount due\n\nEUR 5"),
        ("Items<ul>\n<li>one</li>\n<li>two</li>\n</ul>", "Items\n\none\n\ntwo"),
    ],
)
def test_html_line_breaks_come_from_tags_not_from_the_source(html: str, text: str) -> None:
    assert html_to_text(html) == text


def test_quotes_inside_quotes_are_counted() -> None:
    """Marked quotes are counted, so text is the sender's own again only below the last one."""
    html = (
        'a<blockquote>b<blockquote type="cite">c<blockquote>d</blockquote>e'
        '<blockquote type="cite">f</blockquote>g</blockquote>h</blockquote></blockquote>i'
    )
    assert html_to_text(html).replace("\n\n", "\n").split("\n") == [
        "a", "b", "> c", "> d", "> e", "> f", "> g", "h", "i",
    ]  # fmt: skip


def test_an_end_tag_does_not_search_all_open_quotes() -> None:
    """Counted work instead of time: the list of open quotes must not be gone through."""

    class Open(list):  # type: ignore[type-arg]
        def __iter__(self):
            raise AssertionError("the open quotes were searched")

    extractor = _TextExtractor()
    extractor._blockquotes = Open()
    extractor.feed('a<blockquote>b<blockquote type="cite">c</blockquote>d</blockquote>')
    extractor.close()
    assert "> c" in extractor.text()
