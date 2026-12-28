"""Read ``.eml`` files, directories of them, and mbox archives.

Only the standard library ``email`` and ``mailbox`` packages are used.
"""

from __future__ import annotations

import mailbox
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from inbox_triage.models import Email

_MBOX_SUFFIXES = {".mbox", ".mbx"}
_BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIPPED_TAGS = {"script", "style", "head"}


class _TextExtractor(HTMLParser):
    """Collect the visible text of an HTML body."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._chunks.append(data)

    def text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self._chunks).splitlines()]
        collapsed: list[str] = []
        for line in lines:
            if line or (collapsed and collapsed[-1]):
                collapsed.append(line)
        return "\n".join(collapsed).strip()


def html_to_text(html: str) -> str:
    """Strip tags from ``html`` and return readable plain text."""
    extractor = _TextExtractor()
    extractor.feed(html)
    extractor.close()
    return extractor.text()


def _body_text(message: EmailMessage) -> str:
    """Return the best plain-text rendering of the message body."""
    try:
        part = message.get_body(preferencelist=("plain", "html"))
    except Exception:  # malformed MIME structure
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, UnicodeDecodeError, KeyError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace")
    if not isinstance(content, str):
        return ""
    if part.get_content_type() == "text/html":
        content = html_to_text(content)
    return content.replace("\r\n", "\n").strip()


def parse_bytes(raw: bytes, source: str) -> Email:
    """Parse one RFC 5322 message from ``raw``.

    ``source`` is a human-readable label (usually the file path) kept on the
    result so a digest entry can be traced back to its origin.
    """
    message = message_from_bytes(raw, policy=policy.default)
    assert isinstance(message, EmailMessage)

    name, address = parseaddr(str(message.get("From", "")))
    recipients = tuple(
        addr.lower() for _, addr in getaddresses([str(v) for v in message.get_all("To", [])]) if addr
    )

    sent = None
    raw_date = message.get("Date")
    if raw_date:
        try:
            sent = parsedate_to_datetime(str(raw_date))
        except (TypeError, ValueError):
            sent = None

    headers: dict[str, str] = {}
    for key, value in message.items():
        headers.setdefault(key.lower(), str(value))

    attachments = tuple(
        part.get_filename() or "(unnamed attachment)" for part in message.iter_attachments()
    )

    return Email(
        id=str(message.get("Message-ID", "")).strip() or source,
        source=source,
        subject=" ".join(str(message.get("Subject", "")).split()) or "(no subject)",
        sender_name=name.strip(),
        sender_address=address.strip().lower(),
        recipients=recipients,
        date=sent,
        body=_body_text(message),
        headers=headers,
        attachments=attachments,
    )


def load_eml(path: Path) -> Email:
    """Parse a single ``.eml`` file."""
    return parse_bytes(path.read_bytes(), source=path.as_posix())


def load_mbox(path: Path) -> list[Email]:
    """Parse every message in an mbox archive."""
    box = mailbox.mbox(str(path), create=False)
    try:
        return [
            parse_bytes(box.get_bytes(key), source=f"{path.as_posix()}#{index}")
            for index, key in enumerate(box.keys(), start=1)
        ]
    finally:
        box.close()


def _looks_like_mbox(path: Path) -> bool:
    if path.suffix.lower() in _MBOX_SUFFIXES:
        return True
    with path.open("rb") as handle:
        return handle.read(5) == b"From "


def load_path(path: Path) -> list[Email]:
    """Load messages from a file or a directory.

    * A directory is searched recursively for ``*.eml`` and mbox files.
    * A file is treated as an mbox when it has an mbox suffix or starts with
      an mbox ``From `` separator line, and as a single ``.eml`` otherwise.
    """
    if not path.exists():
        raise FileNotFoundError(f"No such file or directory: {path}")
    if path.is_dir():
        emails: list[Email] = []
        for child in sorted(p for p in path.rglob("*") if p.is_file()):
            suffix = child.suffix.lower()
            if suffix == ".eml":
                emails.append(load_eml(child))
            elif suffix in _MBOX_SUFFIXES:
                emails.extend(load_mbox(child))
        return emails
    if _looks_like_mbox(path):
        return load_mbox(path)
    return [load_eml(path)]
