"""Read ``.eml`` files, mbox archives, Maildir folders and directories of them.

Only the standard library ``email`` and ``mailbox`` packages are used.
"""

from __future__ import annotations

import mailbox
import re
from collections.abc import Callable, Iterable, Iterator
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.header import decode_header
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from functools import partial
from html.parser import HTMLParser
from itertools import accumulate
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from typing import IO

from inbox_triage.models import Email
from inbox_triage.text import clean_inline

_MBOX_SUFFIXES = {".mbox", ".mbx"}
_BLOCK_TAGS = {
    "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "hr", "pre",
    "ul", "ol", "dl", "dt", "dd", "table", "caption", "section", "article", "header", "footer", "main",
    "nav", "aside", "address", "center", "form", "fieldset", "figure", "figcaption",
}  # fmt: skip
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
_MAILDIR_PARTS = ("cur", "new", "tmp")
_HTML_SPACE = re.compile(r"[ \t\r\n\f]+")
_HEADER_END = re.compile(rb"\r?\n\r?\n")
_MBOX_ESCAPED_FROM = re.compile(rb"^>(>*From )", re.MULTILINE)
# The end of the line above each message of an mbox file: "From dana@example.com Mon
# Dec 28 09:00:00 2026", also with a time zone before or after the year.
_MBOX_DATE = re.compile(
    rb"\s(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    rb"\s+\d{1,2}\s+\d{1,2}:\d\d(?::\d\d)?(?:\s+[A-Za-z0-9+:-]+){0,2}\s+(?:19|20)\d\d"
    rb"(?:\s+[+-]\d{4}|\s+remote from \S+)?\s*$",
    re.IGNORECASE,
)
_MAX_MBOX_SEPARATOR = 1000  # characters
_HEADER_NAME = re.compile(rb"([!-9;-~]+)[ \t]*:")
# Headers that only a message has. "Subject:" and "To:" are also fields of a form.
_MESSAGE_HEADERS = {
    b"from", b"date", b"message-id", b"received", b"return-path", b"delivered-to",
    b"mime-version", b"x-mozilla-status", b"x-gm-thrid",
}  # fmt: skip

# A larger message is skipped instead of being read into memory.
DEFAULT_MAX_MESSAGE_BYTES = 25 * 1024 * 1024


class MessageTooLargeError(ValueError):
    """A message is larger than the size limit and was not read."""


class MboxFormatError(ValueError):
    """An mbox file has text that belongs to no message."""


_LOCAL_USER = re.compile(r"[\w.+-]+")  # an address without a domain, such as "root"

# Called with the source label and the error when a message cannot be read.
ErrorHandler = Callable[[str, Exception], None]


class _TextExtractor(HTMLParser):
    """Collect the visible text of an HTML body."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        # Finished stretches of text, each with whether it is a quoted message.
        self._stretches: list[tuple[bool, str]] = []
        self._skip_depth = 0
        self._pre_depth = 0
        self._blockquotes: list[bool] = []  # the open ones: marked as a quoted message?
        self._quote_depth = 0  # how many of them are

    def _end_stretch(self) -> None:
        self._stretches.append((self._quote_depth > 0, "".join(self._chunks)))
        self._chunks = []

    def _open_blockquote(self, attrs: list[tuple[str, str | None]]) -> None:
        # Mail programs mark the message they answer. A plain <blockquote> is
        # something the sender quotes, or just an indent.
        values = {name: (value or "").lower() for name, value in attrs}
        marked = values.get("type") == "cite" or "gmail_quote" in values.get("class", "").split()
        self._end_stretch()
        self._blockquotes.append(marked)
        self._quote_depth += marked

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            if tag == "blockquote":
                self._open_blockquote(attrs)
            self._pre_depth += tag == "pre"
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            if tag == "blockquote" and self._blockquotes:
                self._end_stretch()
                self._quote_depth -= self._blockquotes.pop()
            if tag == "pre" and self._pre_depth:
                self._pre_depth -= 1
            self._chunks.append("\n")
        elif tag in _CELL_TAGS:
            self._chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            # Like a browser: a line break in the source is a space, except in <pre>.
            self._chunks.append(data if self._pre_depth else _HTML_SPACE.sub(" ", data))

    def text(self) -> str:
        self._end_stretch()
        # A message that is one big quote is read as it is. Otherwise spam could
        # hide from the rules in there.
        mark = any(text.strip() for quoted, text in self._stretches if not quoted)
        lines: list[str] = []
        text = ""  # neighbouring stretches of one kind are one text
        for index, (quoted, part) in enumerate(self._stretches):
            text += part
            if index + 1 < len(self._stretches) and self._stretches[index + 1][0] == quoted:
                continue
            for line in text.splitlines():
                line = " ".join(line.split())
                lines.append(f"> {line}" if line and quoted and mark else line)
            text = ""
        collapsed: list[str] = []
        for line in lines:
            if line or (collapsed and collapsed[-1]):
                collapsed.append(line)
        return "\n".join(collapsed).strip()


def html_to_text(html: str) -> str:
    """Strip tags from ``html`` and return readable plain text.

    The message that a reply quotes, if the mail program marked it as such, gets
    ``> `` in front of every line, as in a plain-text reply.
    """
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


#: The parts that hold the text of a message, each with that text.
_Texts = list[tuple[EmailMessage, str]]

# A mailing list program adds its footer as a part of its own: a line like this, then
# the name of the list and an address.
_FOOTER_RULE = re.compile(r"[_=*~-]{3,}[^\S\n]*\n(?!\s*\*?From:)")
_FOOTER_ADDRESS = re.compile(r"https?://|\S@\S|\bunsubscribe\b", re.IGNORECASE)
_MAX_FOOTER = 1000


def _is_list_footer(text: str) -> bool:
    return (
        len(text) <= _MAX_FOOTER
        and _FOOTER_RULE.match(text) is not None
        and _FOOTER_ADDRESS.search(text) is not None
    )


def _children(part: EmailMessage) -> list[EmailMessage]:
    payload = part.get_payload()
    if not isinstance(payload, list):
        return []
    return [child for child in payload if isinstance(child, EmailMessage)]


def _text_parts(part: EmailMessage, parent: str = "") -> _Texts:
    """Return the text parts that are shown one below the other, in their order.

    Of a ``multipart/alternative`` that is one version, the plain text if it is not
    blank. A text part with a file name is an attachment, and attached messages are
    not read.
    """
    content_type = part.get_content_type()
    if content_type == "multipart/alternative":
        best: _Texts = []
        for child in _children(part):
            version = _text_parts(child, content_type)
            if any(text for _, text in version):
                if all(text_part.get_content_type() == "text/plain" for text_part, _ in version):
                    return version
                best = best or version
        return best
    if content_type == "multipart/related":
        return _text_parts(_related_root(part), content_type) if _children(part) else []
    if part.get_content_maintype() == "multipart":
        found: _Texts = []
        seen = set()  # the same text can follow once more as HTML
        for child in _children(part):
            for text_part, text in _text_parts(child, content_type):
                key = "".join(text.split())
                if key not in seen and not (found and _is_list_footer(text)):
                    found.append((text_part, text))
                    seen.add(key)
        return found
    if content_type not in ("text/plain", "text/html"):
        return []
    try:
        named, attached = bool(part.get_filename()), part.is_attachment()
    except Exception:  # malformed Content-Disposition
        return []
    # Some programs name the versions of a text, too: "text/html; name=mail.html".
    if attached or (named and parent not in ("", "multipart/alternative", "multipart/related")):
        return []
    return [(part, _body_text(part, part))]


def _related_root(part: EmailMessage) -> EmailMessage:
    """Return the main part of a ``multipart/related``; the others are its pictures."""
    children = _children(part)
    try:
        start = str(part.get_param("start") or "")
        named = (c for c in children if start and str(c.get("content-id", "")).strip() == start)
        return next(named, children[0])
    except Exception:  # malformed header
        return children[0]


def _read_body(message: EmailMessage) -> tuple[str, tuple[int, ...], set[int]]:
    """Return the text of the message and where it comes from.

    That is the numbers of the lines where its second and later parts start, and the
    ``id()`` of the parts.
    """
    found = _text_parts(message)
    texts = [text for _, text in found if text]
    if texts:
        ends = accumulate(text.count("\n") + 2 for text in texts[:-1])
        return "\n\n".join(texts), tuple(ends), {id(part) for part, _ in found}
    # No such text: take what there is, for example a lone text part with a file name.
    part = _body_part(message)
    return _body_text(message, part), (), set() if part is None else {id(part)}


def _attachment_names(
    part: EmailMessage, body: set[int], parent: str = ""
) -> list[str]:
    """List attachments at any depth, except inside attached messages.

    ``body`` has the ``id()`` of the parts that the text was read from.
    """
    if id(part) in body:
        return []
    content_type = part.get_content_type()
    if part.get_content_maintype() == "multipart":
        return [
            name
            for child in _children(part)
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

    body, part_lines, body_parts = _read_body(message)
    return Email(
        id=headers.get("message-id", "").strip() or source,
        source=source,
        subject=subject,
        sender_name=name,
        sender_address=address,
        recipients=_addresses(_raw_values(message, "to")),
        date=sent,
        body=body,
        headers=headers,
        attachments=tuple(_attachment_names(message, body_parts)),
        from_addresses=_addresses(from_values),
        part_lines=part_lines,
    )


def _too_large(max_bytes: int) -> MessageTooLargeError:
    return MessageTooLargeError(f"larger than the limit of {max_bytes} bytes")


def _read_limited(handle: IO[bytes], max_bytes: int | None) -> bytes:
    """Read a whole message, but never more than ``max_bytes`` (plus one)."""
    if not max_bytes:
        return handle.read()
    data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise _too_large(max_bytes)
    return data


def _unescape_mbox_from(raw: bytes) -> bytes:
    """Undo the mbox escaping of body lines that start with ``From ``."""
    headers_end = _HEADER_END.search(raw)
    if headers_end is None:
        return raw
    cut = headers_end.end()
    return raw[:cut] + _MBOX_ESCAPED_FROM.sub(rb"\1", raw[cut:])


def load_eml(path: Path, max_bytes: int | None = DEFAULT_MAX_MESSAGE_BYTES) -> Email:
    """Parse a single ``.eml`` file.

    Raises :class:`MessageTooLargeError` when it is larger than ``max_bytes``
    (``None`` or 0: no limit).
    """
    with path.open("rb") as handle:
        raw = _read_limited(handle, max_bytes)
    return parse_bytes(raw, source=path.as_posix())


def _parse_each(
    messages: Iterable[tuple[str, Callable[[], bytes]]], on_error: ErrorHandler | None
) -> list[Email]:
    """Parse every message, given as its source and a function that reads it."""
    emails: list[Email] = []
    for source, read in messages:
        try:
            # As mailbox.get_bytes does: on Windows the standard library
            # writes "\r\n", which turns a stored "\r\n" into "\r\r\n".
            emails.append(parse_bytes(read().replace(mailbox.linesep, b"\n"), source=source))
        except Exception as exc:
            if on_error is None:
                raise
            on_error(source, exc)
    return emails


def _mbox_messages(handle: IO[bytes]) -> tuple[list[tuple[int, int]], bool]:
    """Return where each message of an mbox file starts and ends.

    Also tells whether there is text above the first message, or without any message.

    Not every program writes ">From " for a line of text that starts with "From ", so
    such a line starts a message only if it is the first line of the file, if it ends
    with a date as separators do, or if the headers of a message follow it directly.
    Some programs write no date, or only "From ".
    """
    found: list[tuple[int, int]] = []  # where the message before it ends, where its own starts
    unsure: tuple[int, int] | None = None  # the same for a line that may be a separator
    headers = known = 0  # how many headers follow it, and how many of them only mail has
    name_only = False  # may every header count?
    position = 0
    blank: int | None = None  # the position of the line before, if that is blank
    first_text: int | None = None  # the position of the first line that is not blank
    while line := handle.readline():
        here, position = position, position + len(line)
        # Some editors put a byte order mark at the start of a file. It can also stand
        # further down, where two such files were joined.
        text = line.removeprefix(_UTF8_BOM).rstrip(b"\r\n")
        if unsure:
            header = _HEADER_NAME.match(text)
            if header or (headers and text[:1] in (b" ", b"\t")):
                if header:
                    headers += 1
                    known += name_only or header[1].lower() in _MESSAGE_HEADERS
                blank = None
                continue
            # Headers end with a blank line. One like "Date: Friday is fine" can also
            # be text, two before another line are a message with a damaged header.
            if known >= (2 if text else 1):
                found.append(unsure)
            unsure = None
        if text.startswith(b"From "):
            separator = (here if blank is None else blank, position)
            if first_text is None or (len(text) <= _MAX_MBOX_SEPARATOR and _MBOX_DATE.search(text)):
                found.append(separator)
            else:
                unsure, headers, known = separator, 0, 0
                name_only = len(text.split()) <= 2  # "From ", "From -", "From dana"
        blank = None if text else here
        if text and first_text is None:
            first_text = here
    if unsure and known:
        found.append(unsure)
    ends = [end for end, _ in found[1:]] + [position if blank is None else blank]
    stray = first_text is not None and (not found or found[0][0] > first_text)
    return [(start, end) for (_, start), end in zip(found, ends, strict=False)], stray


def load_mbox(
    path: Path,
    on_error: ErrorHandler | None = None,
    max_bytes: int | None = DEFAULT_MAX_MESSAGE_BYTES,
) -> list[Email]:
    """Parse every message in an mbox archive.

    With ``on_error``, a message that cannot be read, or is larger than
    ``max_bytes``, is reported and skipped. So is text above the first "From " line, and a
    file without one (:class:`MboxFormatError`); an empty file has no messages.
    """
    with path.open("rb") as handle:

        def read(start: int, end: int) -> bytes:
            if max_bytes and end - start > max_bytes:
                raise _too_large(max_bytes)
            handle.seek(start)
            return _unescape_mbox_from(handle.read(end - start))

        messages, stray = _mbox_messages(handle)
        if stray:
            error = MboxFormatError(
                'the text above the first "From " line belongs to no message'
                if messages
                else 'not an mbox file: no line starts with "From " as its messages do'
                " (is it a single message? then name it .eml)"
            )
            if on_error is None:
                raise error
            on_error(path.as_posix(), error)
        return _parse_each(
            (
                (f"{path.as_posix()}#{number}", partial(read, start, end))
                for number, (start, end) in enumerate(messages, start=1)
            ),
            on_error,
        )


def _has_mode(path: Path, test: Callable[[int], bool]) -> bool:
    """Like ``path.is_dir()`` or ``path.is_file()``, but raise when access is denied.

    From Python 3.14 those two say "no" then, and the file would be missed silently.
    """
    try:
        return test(path.stat().st_mode)
    except PermissionError:
        raise
    except (OSError, ValueError):  # not there, or not a name that can exist
        return False


def is_maildir(path: Path) -> bool:
    """Tell whether ``path`` is a Maildir folder (it has ``cur`` and ``new``)."""
    return _has_mode(path / "cur", S_ISDIR) and _has_mode(path / "new", S_ISDIR)


def load_maildir(
    path: Path,
    on_error: ErrorHandler | None = None,
    max_bytes: int | None = DEFAULT_MAX_MESSAGE_BYTES,
) -> list[Email]:
    """Parse every message in the ``cur`` and ``new`` parts of a Maildir folder.

    The folder is only read: nothing is moved from ``new`` to ``cur`` and no
    flags are changed. If one of the two parts cannot be read, the other one still is.
    """
    messages: dict[str, Path] = {}
    for part in (path / "cur", path / "new"):
        try:
            for file in part.iterdir():
                if not _has_mode(file, S_ISDIR):
                    # The name without its flags, as in "1767225600.1.host:2,S".
                    messages[file.name.partition(":")[0]] = file
        except OSError as exc:
            if on_error is None:
                raise
            on_error(part.as_posix(), exc)

    def read(file: Path) -> bytes:
        with file.open("rb") as handle:
            return _read_limited(handle, max_bytes)

    return _parse_each(
        ((f"{path.as_posix()}#{key}", partial(read, file)) for key, file in sorted(messages.items())),
        on_error,
    )


def _starts_with_from(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(8).removeprefix(_UTF8_BOM).startswith(b"From ")


def is_stored_mail(path: Path) -> bool:
    """Tell whether ``path`` holds mail though its name does not say so.

    That is an mbox file with another extension or none, or a place inside a Maildir
    folder, where every file is a message.
    """
    try:
        if path.parent.name in _MAILDIR_PARTS and is_maildir(path.parent.parent):
            return True
        return _has_mode(path, S_ISREG) and _starts_with_from(path)
    except OSError:  # not readable
        return False


def _looks_like_mbox(path: Path) -> bool:
    return path.suffix.lower() in _MBOX_SUFFIXES or _starts_with_from(path)


def _scan(directory: Path, on_error: ErrorHandler | None) -> Iterator[tuple[str, Path]]:
    """Yield ``(kind, path)`` for every mail source under ``directory``, in name order."""
    skipped: tuple[str, ...] = ()
    try:
        if is_maildir(directory):
            yield "maildir", directory
            skipped = _MAILDIR_PARTS
        children = sorted(directory.iterdir())
    except OSError as exc:
        if on_error is None:
            raise
        on_error(directory.as_posix(), exc)
        return
    for child in children:
        try:
            if _has_mode(child, S_ISDIR):
                if child.name not in skipped and not child.is_symlink():
                    yield from _scan(child, on_error)
            elif _has_mode(child, S_ISREG):
                suffix = child.suffix.lower()
                if suffix == ".eml":
                    yield "eml", child
                elif suffix in _MBOX_SUFFIXES or (not suffix and _starts_with_from(child)):
                    yield "mbox", child
        except OSError as exc:
            if on_error is None:
                raise
            on_error(child.as_posix(), exc)


def load_path(
    path: Path,
    on_error: ErrorHandler | None = None,
    max_bytes: int | None = DEFAULT_MAX_MESSAGE_BYTES,
) -> list[Email]:
    """Load messages from a file or a directory.

    * A directory is searched recursively for ``*.eml`` files, mbox files
      (``.mbox``, ``.mbx``, or no extension and a first line starting with
      ``From ``) and Maildir folders (a directory with ``cur`` and ``new``).
    * A file is treated as an mbox when it has an mbox suffix or starts with
      an mbox ``From `` separator line, and as a single ``.eml`` otherwise.

    An unreadable folder, file or message, or one larger than ``max_bytes``
    (``None`` or 0: no limit), raises, unless ``on_error`` is given: then it is
    called with the source and the exception, and loading continues.
    """
    try:
        if not _has_mode(path, lambda mode: True):
            raise FileNotFoundError(f"No such file or directory: {path}")
    except PermissionError as exc:  # the folder that it is in cannot be entered
        if on_error is None:
            raise
        on_error(path.as_posix(), exc)
        return []
    sources: list[tuple[str, Path]]
    if path.is_dir():
        sources = list(_scan(path, on_error))
    else:
        sources = [("file", path)]

    emails: list[Email] = []
    for kind, file in sources:
        try:
            if kind == "file":
                kind = "mbox" if _looks_like_mbox(file) else "eml"
            if kind == "eml":
                emails.append(load_eml(file, max_bytes))
            elif kind == "mbox":
                emails.extend(load_mbox(file, on_error, max_bytes))
            else:
                emails.extend(load_maildir(file, on_error, max_bytes))
        except Exception as exc:
            if on_error is None:
                raise
            on_error(file.as_posix(), exc)
    return emails
