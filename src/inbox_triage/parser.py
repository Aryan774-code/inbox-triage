"""Read ``.eml`` files, directories of them, and mbox archives.

Only the standard library ``email`` and ``mailbox`` packages are used.
"""

from __future__ import annotations

import mailbox
import re
from collections.abc import Callable
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.header import decode_header
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from inbox_triage.models import Email
from inbox_triage.text import clean_inline

_MBOX_SUFFIXES = {".mbox", ".mbx"}
_BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_CELL_TAGS = {"td", "th"}
# Not "head": its end tag is optional in HTML, so skipping it can lose the body.
_SKIPPED_TAGS = {"script", "style", "title"}

_UTF8_BOM = b"\xef\xbb\xbf"
_SURROGATES = re.compile("[\ud800-\udfff]")
_ADDRESS = re.compile(
    r'(?:"[^"\x00-\x1f]*"|[^\s\x00-\x1f@"<>(),:;]+)@'
    r'(?:\[[^\s\x00-\x1f\[\]]+\]|[^\s\x00-\x1f@"<>(),:;\[\]]+)'
)
_MAX_STRUCTURED_HEADER = 10_000  # characters
_LOCAL_USER = re.compile(r"[\w.+-]+")  # an address without a domain, such as "root"

# Called with the source label and the error when a message cannot be read.
ErrorHandler = Callable[[str, Exception], None]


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
        elif tag in _CELL_TAGS:
            self._chunks.append(" ")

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


def _undecodable_to_text(value: str) -> str:
    """Decode raw non-ASCII header bytes, which ``email`` keeps as surrogates."""
    if _SURROGATES.search(value):
        value = value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return value


def _decode_words(value: str) -> str:
    """Decode RFC 2047 encoded words without ever failing."""
    try:
        parts = decode_header(value)
    except (HeaderParseError, ValueError):
        return _undecodable_to_text(value)
    text = ""
    for part, charset in parts:
        if isinstance(part, bytes):
            try:
                part = part.decode(charset or "utf-8", "replace")
            except (LookupError, ValueError):  # unknown or unusable charset
                part = part.decode("utf-8", "replace")
        text += part
    return _undecodable_to_text(text)


def _headers(message: EmailMessage) -> list[tuple[str, str]]:
    """Return every header as text.

    The structured header parser of some Python versions raises on malformed
    values (for example ``To: <``), and it is very slow on huge ones, so those
    get a plain decoding instead.
    """
    headers = []
    for name, raw in message.raw_items():
        value = _decode_words(" ".join(str(raw).split()))
        if len(value) <= _MAX_STRUCTURED_HEADER:
            try:
                value = str(message.policy.header_fetch_parse(name, raw))
            except Exception:  # the header parser fails with many exception types
                pass
        headers.append((name.lower(), _SURROGATES.sub("\ufffd", value)))
    return headers


def _split_mailboxes(value: str) -> list[tuple[str, str]]:
    """Split a raw address header into ``(display text, address)`` pairs.

    Quoted strings, comments and ``<...>`` are recognised before encoded words
    are decoded. Text in a display name, however it is written, is therefore
    never taken for the address: ``a@x.example <b@y.example>`` is ``b@y.example``.
    """
    mailboxes: list[tuple[str, str]] = []
    # Text collected for the current mailbox, by where it was found.
    outside: list[str] = []
    comment: list[str] = []
    angle: list[str] = []
    has_angle = False

    def finish() -> None:
        nonlocal has_angle
        if has_angle:
            display, address = "".join(outside or comment), "".join(angle).strip()
            if address.startswith("@"):  # obsolete route: <@relay.example:user@host>
                address = address.partition(":")[2]
        else:
            display = "".join(comment)
            address = re.sub(r"\s*@\s*", "@", "".join(outside)).strip()
        display = " ".join(display.split())
        if display or address:
            mailboxes.append((display, address))
        for collected in (outside, comment, angle):
            collected.clear()
        has_angle = False

    i, depth, in_angle, quotes_close = 0, 0, False, True
    while i < len(value):
        char = value[i]
        if depth:
            depth += (char == "(") - (char == ")")
            if depth:
                comment.append(char)
        elif char == '"' and quotes_close:
            end = i + 1
            while end < len(value) and value[end] != '"':
                end += 2 if value[end] == "\\" else 1
            if end >= len(value):  # unterminated: ignore this and any later quote
                quotes_close = False
                i += 1
                continue
            quoted = value[i + 1 : end]
            # Keep the quotes of a quoted local part: "a b"@host
            if in_angle or value[end + 1 : end + 2] == "@":
                quoted = f'"{quoted}"'
            else:
                quoted = re.sub(r"\\(.)", r"\1", quoted)
            (angle if in_angle else outside).append(quoted)
            i = end
        elif char == "(":
            depth = 1
        elif in_angle:
            if char == ">":
                in_angle = False
            else:
                angle.append(char)
        elif char == "<":
            in_angle = has_angle = True
            angle.clear()  # the last <...> is the address
        elif char in ",;":
            finish()
        elif char == ":":
            outside.clear()  # group name, as in "undisclosed-recipients:;"
        else:
            outside.append(char)
        i += 1
    finish()
    return mailboxes


def _raw_values(message: EmailMessage, name: str) -> list[str]:
    return [
        " ".join(str(raw).split()) for key, raw in message.raw_items() if key.lower() == name
    ]


def _addresses(values: list[str]) -> tuple[str, ...]:
    """Return every valid address in the raw header ``values``, lower-cased."""
    return tuple(
        _undecodable_to_text(address).lower()
        for value in values
        for _, address in _split_mailboxes(value)
        if _ADDRESS.fullmatch(address)
    )


def _sender(values: list[str]) -> tuple[str, str]:
    """Return the display name and address of the first author in ``From``."""
    if not values:
        return "", ""
    mailboxes = _split_mailboxes(values[0])
    leading: list[str] = []
    for display, address in mailboxes:
        if _ADDRESS.fullmatch(address):
            # An unquoted comma splits "Doe, Jane <jane@x>"; put the name back.
            name = ", ".join([*leading, display] if display else leading)
            return _decode_words(name).strip(), _undecodable_to_text(address).lower()
        leading.append(display or address)
    if mailboxes and _LOCAL_USER.fullmatch(mailboxes[0][1]):
        display, address = mailboxes[0]
        return _decode_words(display).strip(), address.lower()
    return _decode_words(", ".join(leading)).strip(), ""  # keep the text visible


def _body_part(message: EmailMessage) -> EmailMessage | None:
    try:
        part = message.get_body(preferencelist=("plain", "html"))
    except Exception:  # malformed MIME structure
        return None
    return part if isinstance(part, EmailMessage) else None


def _body_text(message: EmailMessage, part: EmailMessage | None) -> str:
    """Return the best plain-text rendering of the message body."""
    if part is None:
        if message.get_content_maintype() != "multipart" or message.is_multipart():
            return ""
        part = message  # a multipart message without a boundary was never split
    data = part.get_payload(decode=True)
    raw = data if isinstance(data, bytes) else b""
    try:
        content = part.get_content()
    except Exception:  # unknown or unusable charset
        content = raw.decode("utf-8", errors="replace")
    if not isinstance(content, str):
        return ""
    if "\ufffd" in content:  # wrong or missing charset; most often it is UTF-8
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
    content = _SURROGATES.sub("\ufffd", content)
    if part.get_content_type() == "text/html":
        content = html_to_text(content)
    return content.replace("\r\n", "\n").strip()


def _attachment_names(
    part: EmailMessage, body: EmailMessage | None, parent: str = ""
) -> list[str]:
    """List attachments at any depth, except inside attached messages."""
    if part is body:
        return []
    content_type = part.get_content_type()
    if part.get_content_maintype() == "multipart":
        children = part.get_payload()
        if not isinstance(children, list):
            return []
        return [
            name
            for child in children
            if isinstance(child, EmailMessage)
            for name in _attachment_names(child, body, content_type)
        ]
    try:
        name = " ".join(_SURROGATES.sub("\ufffd", part.get_filename() or "").split())
        attached = part.is_attachment()
    except Exception:  # malformed Content-Disposition
        name, attached = "", True
    if not name and not attached:
        inline_text = content_type in ("text/plain", "text/html")
        lone_text = not parent and part.get_content_maintype() == "text"
        if inline_text or lone_text or parent == "multipart/alternative":
            return []
    return [name or "(unnamed attachment)"]


def parse_bytes(raw: bytes, source: str) -> Email:
    """Parse one RFC 5322 message from ``raw``.

    ``source`` is a human-readable label (usually the file path) kept on the
    result so a digest entry can be traced back to its origin.
    """
    message = message_from_bytes(raw.removeprefix(_UTF8_BOM), policy=policy.default)
    assert isinstance(message, EmailMessage)

    headers: dict[str, str] = {}
    for key, value in _headers(message):
        headers.setdefault(key, value)

    from_values = _raw_values(message, "from")
    name, address = _sender(from_values)

    sent = None
    if headers.get("date"):
        try:
            sent = parsedate_to_datetime(headers["date"])
        except (TypeError, ValueError, OverflowError):
            sent = None

    subject = " ".join(headers.get("subject", "").split())
    if not clean_inline(subject):  # empty, or nothing but control characters
        subject = "(no subject)"

    body_part = _body_part(message)
    return Email(
        id=headers.get("message-id", "").strip() or source,
        source=source,
        subject=subject,
        sender_name=name,
        sender_address=address,
        recipients=_addresses(_raw_values(message, "to")),
        date=sent,
        body=_body_text(message, body_part),
        headers=headers,
        attachments=tuple(_attachment_names(message, body_part)),
        from_addresses=_addresses(from_values),
    )


def load_eml(path: Path) -> Email:
    """Parse a single ``.eml`` file."""
    return parse_bytes(path.read_bytes(), source=path.as_posix())


def load_mbox(path: Path, on_error: ErrorHandler | None = None) -> list[Email]:
    """Parse every message in an mbox archive.

    With ``on_error``, a message that cannot be read is reported and skipped.
    """
    emails: list[Email] = []
    box = mailbox.mbox(str(path), create=False)
    try:
        for index, key in enumerate(box.keys(), start=1):
            source = f"{path.as_posix()}#{index}"
            try:
                emails.append(parse_bytes(box.get_bytes(key), source=source))
            except Exception as exc:
                if on_error is None:
                    raise
                on_error(source, exc)
    finally:
        box.close()
    return emails


def _looks_like_mbox(path: Path) -> bool:
    if path.suffix.lower() in _MBOX_SUFFIXES:
        return True
    with path.open("rb") as handle:
        return handle.read(5) == b"From "


def load_path(path: Path, on_error: ErrorHandler | None = None) -> list[Email]:
    """Load messages from a file or a directory.

    * A directory is searched recursively for ``*.eml`` and mbox files.
    * A file is treated as an mbox when it has an mbox suffix or starts with
      an mbox ``From `` separator line, and as a single ``.eml`` otherwise.

    An unreadable file or message raises, unless ``on_error`` is given: then it
    is called with the source and the exception, and loading continues.
    """
    if not path.exists():
        raise FileNotFoundError(f"No such file or directory: {path}")
    scanning = path.is_dir()
    if scanning:
        files = [
            p
            for p in sorted(path.rglob("*"))
            if p.is_file() and p.suffix.lower() in {".eml", *_MBOX_SUFFIXES}
        ]
    else:
        files = [path]

    emails: list[Email] = []
    for file in files:
        try:
            if scanning and file.suffix.lower() == ".eml" or not _looks_like_mbox(file):
                emails.append(load_eml(file))
            else:
                emails.extend(load_mbox(file, on_error))
        except Exception as exc:
            if on_error is None:
                raise
            on_error(file.as_posix(), exc)
    return emails
