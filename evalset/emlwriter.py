"""Turn a :class:`Spec` into the bytes of an ``.eml`` file.

The messages are built as raw bytes, not with ``email.generator``, so the files
are the same on every Python version.
"""

from __future__ import annotations

import base64
import quopri
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape

RECIPIENT = "Alex Rivera <alex.rivera@example.com>"
CATEGORIES = ("urgent", "action-needed", "invoice", "newsletter", "spam-like", "personal")
_OFFSETS = (0, 60, -300, 330, 0, 120)  # minutes east of UTC
_START = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Spec:
    """One message: its label, its content and how it is encoded."""

    category: str
    name: str
    address: str
    subject: str
    body: str
    # plain, plain-qp, plain-b64, plain-latin1, html, html-qp, html-b64, alt,
    # alt-blank, rfc822 (``forwarded`` is attached as a message)
    kind: str = "plain"
    headers: tuple[tuple[str, str], ...] = ()
    attachments: tuple[str, ...] = ()
    # How non-ASCII header text is written: b, q, latin1q or raw8.
    header_encoding: str = "b"
    html: str | None = None  # the HTML body, when it is not made from ``body``
    forwarded: tuple[str, str, str] | None = None  # (from, subject, body) for rfc822
    tags: tuple[str, ...] = field(default=())


def _encoded_word(text: str, how: str) -> str:
    if text.isascii():
        return text
    if how == "raw8":
        return text
    if how == "latin1q":
        data = quopri.encodestring(text.encode("iso-8859-1"), header=True).decode("ascii")
        return f"=?iso-8859-1?Q?{data.replace('?', '=3F')}?="
    words = []
    chunk = ""
    for char in text:  # at most 39 bytes a word, split between characters
        if len((chunk + char).encode("utf-8")) > 39:
            words.append(chunk)
            chunk = ""
        chunk += char
    words.append(chunk)
    encoded = []
    for word in words:
        raw = word.encode("utf-8")
        if how == "q":
            data = quopri.encodestring(raw, header=True).decode("ascii").replace("?", "=3F")
            encoded.append(f"=?utf-8?Q?{data}?=")
        else:
            encoded.append(f"=?utf-8?B?{base64.b64encode(raw).decode('ascii')}?=")
    return "\n ".join(encoded)


def _display_name(name: str, how: str) -> str:
    if name.isascii():
        return f'"{name}"' if any(c in name for c in ",.:;@<>()") else name
    return _encoded_word(name, how)


def _wrap64(data: bytes) -> str:
    text = base64.b64encode(data).decode("ascii")
    return "\n".join(text[i : i + 76] for i in range(0, len(text), 76))


def to_html(body: str, title: str) -> str:
    """A plain HTML rendering of ``body``, with the parts a real sender adds."""
    paragraphs = "\n".join(
        "<p>" + "<br>\n".join(escape(line) for line in block.split("\n")) + "</p>"
        for block in body.split("\n\n")
    )
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n"
        f"<title>{escape(title)}</title>\n"
        "<style>body { font-family: sans-serif; } .x { color: #999; }</style>\n"
        "</head>\n<body>\n"
        f"{paragraphs}\n"
        "</body>\n</html>"
    )


def _text_part(content: str, subtype: str, encoding: str, charset: str = "utf-8") -> str:
    raw = content.encode(charset)
    if encoding == "qp":
        payload = quopri.encodestring(raw).decode("ascii").rstrip("\n")
        cte = "quoted-printable"
    elif encoding == "b64":
        payload = _wrap64(raw)
        cte = "base64"
    else:
        payload = content
        cte = "7bit" if content.isascii() else "8bit"
    return (
        f'Content-Type: text/{subtype}; charset="{charset}"\n'
        f"Content-Transfer-Encoding: {cte}\n\n{payload}\n"
    )


def _multipart(subtype: str, parts: list[str], boundary: str) -> str:
    joined = "".join(f"--{boundary}\n{part}" for part in parts)
    return f'Content-Type: multipart/{subtype}; boundary="{boundary}"\n\n{joined}--{boundary}--\n'


def _body(spec: Spec, number: int) -> str:
    kind, _, encoding = spec.kind.partition("-")
    html = spec.html if spec.html is not None else to_html(spec.body, spec.subject)
    if kind == "plain" and encoding == "latin1":
        main = _text_part(spec.body, "plain", "", "iso-8859-1")
    elif kind == "plain":
        main = _text_part(spec.body, "plain", encoding)
    elif kind == "html":
        main = _text_part(html, "html", encoding)
    elif kind == "alt":
        plain = "" if encoding == "blank" else spec.body
        main = _multipart(
            "alternative",
            [_text_part(plain, "plain", ""), _text_part(html, "html", "")],
            f"=_alt_{number:03d}",
        )
    elif kind == "rfc822":
        assert spec.forwarded is not None
        sender, subject, body = spec.forwarded
        inner = (
            "Content-Type: message/rfc822\nContent-Disposition: inline\n\n"
            f"From: {sender}\nTo: someone@example.org\nSubject: {subject}\n"
            f"Date: Fri, 18 Dec 2026 10:00:00 +0000\n"
            f"Message-ID: <fwd-{number:03d}@mail.example.org>\n"
            f"MIME-Version: 1.0\n{_text_part(body, 'plain', '')}"
        )
        main = _multipart("mixed", [_text_part(spec.body, "plain", ""), inner], f"=_fwd_{number:03d}")
    else:
        raise ValueError(f"unknown kind {spec.kind!r}")
    if not spec.attachments:
        return main
    files = [
        "Content-Type: application/octet-stream\nContent-Transfer-Encoding: base64\n"
        f'Content-Disposition: attachment; filename="{name}"\n\n'
        f"{_wrap64(b'placeholder attachment for inbox-triage evaluation data: ' + name.encode())}\n"
        for name in spec.attachments
    ]
    return _multipart("mixed", [main, *files], f"=_mix_{number:03d}")


def render(spec: Spec, number: int) -> bytes:
    """Return message ``number`` as the bytes of an ``.eml`` file."""
    sent = _START + timedelta(minutes=97 * number)
    sent = sent.astimezone(timezone(timedelta(minutes=_OFFSETS[number % len(_OFFSETS)])))
    how = spec.header_encoding
    lines = [
        f"From: {_display_name(spec.name, how)} <{spec.address}>",
        f"To: {RECIPIENT}",
        f"Subject: {_encoded_word(spec.subject, how)}",
        f"Date: {format_datetime(sent)}",
        f"Message-ID: <eval-{number:03d}@mail.example.com>",
        "MIME-Version: 1.0",
        *(f"{name}: {value}" for name, value in spec.headers),
    ]
    text = "\n".join(lines) + "\n" + _body(spec, number)
    charset = "iso-8859-1" if spec.kind == "plain-latin1" else "utf-8"
    head, _, rest = text.partition("\n\n")
    # Headers written "raw8" are UTF-8 bytes whatever the body charset is.
    return head.encode("utf-8") + b"\n\n" + rest.encode(charset)


def forward(note: str, sender: str, subject: str, body: str, style: str = "gmail") -> str:
    """A body with ``note`` on top of a forwarded message, as mail programs write it."""
    if style == "outlook":
        header = (
            "-----Original Message-----\n"
            f"From: {sender}\nSent: Friday, December 18, 2026 10:00 AM\n"
            f"To: Team\nSubject: {subject}"
        )
    elif style == "apple":
        header = (
            "Begin forwarded message:\n\n"
            f"From: {sender}\nSubject: {subject}\nDate: 18 December 2026 at 10:00:00 GMT"
        )
    else:
        header = (
            "---------- Forwarded message ---------\n"
            f"From: {sender}\nDate: Fri, 18 Dec 2026 at 10:00\nSubject: {subject}\nTo: Team"
        )
    return f"{note}\n\n{header}\n\n{body}"


LIST = (("List-Unsubscribe", "<https://lists.example.org/unsubscribe?u=4471>"),)
LIST_ID = (("List-Id", "Announcements <announce.lists.example.org>"),)
HIGH = (("Importance", "high"), ("X-Priority", "1"))
