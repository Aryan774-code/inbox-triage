"""Heuristic extraction of action items and dates from a message body."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date, timedelta

from inbox_triage.models import DateMention

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

_MONTH_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ORDINAL = r"(?:st|nd|rd|th)?"
# Another number after a day and a month is a time or a count: "15 January 1700
# CET", "January 15, 1200 brochures".
_YEAR = r"(?:,?\s+(19[6-9]\d|20\d{2})\b)?"

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:\b|(?=T\d))")
# The day is not a part of a time: "17:30 Dec 28", "January 17:30".
_DAY_MONTH = re.compile(
    rf"(?<!\d:)\b(\d{{1,2}})({_ORDINAL})\s+({_MONTH_RE})\b\.?{_YEAR}", re.IGNORECASE
)
_MONTH_DAY = re.compile(
    rf"\b({_MONTH_RE})\b\.?\s+(\d{{1,2}})({_ORDINAL})\b(?!:\d){_YEAR}", re.IGNORECASE
)
# "may" is also a verb: "the top 5 may be wrong", "Reply before 5 May be too late".
_MAY_AS_VERB = re.compile(
    r"\s+(?:be|have|not|need|want|also|well|still|take|cause|require|apply|vary)\b", re.IGNORECASE
)
_RELATIVE = re.compile(r"\b(today|tonight|tomorrow)\b", re.IGNORECASE)
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b", re.IGNORECASE)

# What may stand between a weekday name and the date it belongs to.
_DATE_GAP = re.compile(r"[\s,.]*(?:the\s+)?", re.IGNORECASE)

# Wording directly before a date that makes it a due date, as in "by Friday",
# "due date: 15 January" or "expires on 2026-12-30".
_DUE_BEFORE = re.compile(
    r"\b(?:by|before|no later than|due(?:\s+date)?|deadline|expir(?:es?|ing|y)(?:\s+date)?)\b"
    r"(?:[\s:,]+(?:is|on|by|the|this|next|end|of|day|close|business|eod|cob|noon|midnight|at"
    rf"|\d{{1,2}}(?::\d{{2}})?(?:\s?[ap]m)?|{'|'.join(_WEEKDAYS)})\b)*[\s:,]*$",
    re.IGNORECASE,
)
_DUE_CONTEXT_CHARS = 60

# A yearless date this far in the past is assumed to mean next year.
_PAST_TOLERANCE_DAYS = 60

_ACTION_PATTERNS = re.compile(
    r"\bplease\b"
    r"|\b(?:can|could|would|will) you\b"
    r"|\b(?:we|i) need\b"
    r"|\bneeds? to\b"
    r"|\byou must\b|\bmust be\b"
    r"|\baction required\b"
    r"|\b(?:remember|don['\u2019]?t forget|do not forget) to\b"
    r"|\bdeadline\b"
    r"|\bdue (?:on|by)\b"
    r"|^\s*(?:todo|action)\s*:",
    re.IGNORECASE,
)
_NOT_ACTIONS = re.compile(
    r"\bplease find\b|do not reply|don['\u2019]?t reply|unsubscribe|view (?:this email )?in (?:your )?browser"
    r"|manage your preferences",
    re.IGNORECASE,
)
# "You do not need to do anything" and "no need to reply" ask for nothing.
_NEGATED_NEED = re.compile(
    r"\b(?:(?:do|does|did|will|would|should) not|(?:do|does|did|wo|would|should)n['\u2019]?t|no|not|never)"
    r"\s+need(?:s|ed)?(?:\s+to)?\b|\bneed(?:s|ed)? not\b",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)]|\[[ xX]?\])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
# The line above the quote of a reply. Some mail programs indent it or wrap it.
_REPLY_HEADER = re.compile(r"^On .{5,200} wrote:$")
_REPLY_HEADER_START = re.compile(r"^(?:On|Am|Le|El|Em|Il|Op)\s")
_REPLY_HEADER_LINES = 3
# It says when the message was sent, or by which address. "On page 4 the author
# wrote:" does not, and is a heading only if the quote below it is marked.
_SENT_OR_ADDRESS = re.compile(
    rf"@|\d:\d\d|\b(?:19|20)\d\d\b|\d[./-]\d{{1,2}}[./-]\d"
    rf"|\d{{1,2}}{_ORDINAL}\s+(?:{_MONTH_RE})\b|\b(?:{_MONTH_RE})\.?\s+\d",
    re.IGNORECASE,
)
# "On Monday 28 December we met. Kim wrote:" is text, not one heading over two lines.
_SENTENCE_INSIDE = re.compile(r"[a-z]{2}[.!?]\s+[A-Z]")
# Outlook puts the earlier message under one of these, without ">" marks.
_ORIGINAL_MESSAGE = re.compile(
    r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.IGNORECASE
)
# The line German, French, Spanish, Portuguese, Italian and Dutch mail programs
# put above a quote. It always holds a date, so a line without a digit is text.
_FOREIGN_REPLY_HEADER = re.compile(
    r"^(?=.*\d)(?:Am .{5,200} schrieb .{1,200}|Le .{5,200} a écrit|El .{5,200} escribió"
    r"|Em .{5,200} escreveu|Il .{5,200} ha scritto|Op .{5,200} schreef .{1,200})\s*:$"
)
_OUTLOOK_RULE = re.compile(r"^\s*_{10,}\s*$")
_OUTLOOK_FROM = re.compile(r"^\s*From:\s+\S")
# Outlook also writes the header of the earlier message with nothing above it.
# One such line proves nothing ("From: Paris"), so sender, date and subject must
# all be there, in one block.
_HEADER_LINE = re.compile(r"^\s*\*?([^\W\d_][^:*\n]{0,24}?)\s*(?:\*\s*:|:\s*\*?)(.*)$")
_SENDER_LABELS = {"from", "von", "de", "da", "van"}
_DATE_LABELS = {
    "sent", "date", "gesendet", "datum", "envoyé", "envoyé le", "enviado", "enviado el",
    "enviado em", "enviada em", "fecha", "data", "inviato", "verzonden",
}  # fmt: skip
_SUBJECT_LABELS = {"subject", "betreff", "objet", "asunto", "assunto", "oggetto", "onderwerp"}
_HEADER_BLOCK_LINES = 30
# In a forward the earlier message is the content, not a quote.
# The prefix may stand behind tags that mail servers add, such as "[EXTERNAL]".
_SUBJECT_TAGS = r"^\s*(?:\[[^\]]*\]\s*)*"
_FORWARD_SUBJECT = re.compile(
    _SUBJECT_TAGS + r"(?:fwd?|wg|tr|rv|enc|i|doorst)\s*:", re.IGNORECASE
)
# The line mail programs put above it: "---------- Forwarded message ---------" or
# "Begin forwarded message:", in the languages of the reply headers.
_FORWARD_WORDS = (
    r"(?:forwarded message|weitergeleiteten? nachricht|message (?:transféré|transmis)"
    r"|mensaje reenviado|mensagem (?:re)?encaminhada|messaggio inoltrato|doorgestuurd bericht)"
)
_FORWARD_MARKER = re.compile(
    rf"^\s*(?:-{{2,}}\s*{_FORWARD_WORDS}\s*-{{2,}}"
    rf"|(?:begin|anfang der|début du|inicio del|início da|inizio(?: del)?)\s+{_FORWARD_WORDS}\s*:)\s*$",
    re.IGNORECASE,
)
# "Re:" and its German, Dutch, Portuguese and Italian forms.
_REPLY_SUBJECT = re.compile(
    _SUBJECT_TAGS + r"(?:re|aw|antw|res|r|rif)\s*(?:[\[(]\d+[\])]\s*)?:", re.IGNORECASE
)
_QUOTE_MARKS = re.compile(r"^\s*>[>\s]*")
# mbox files store a body line that starts with "From " as ">From ".
_MBOX_ESCAPED_FROM = re.compile(r"^>(From .*)$")


def is_reply(subject: str, headers: Mapping[str, str]) -> bool:
    """Tell whether a message answers another one: by its headers (lower-case names) or subject."""
    return any(headers.get(name) for name in ("in-reply-to", "references")) or bool(
        _REPLY_SUBJECT.match(subject)
    )


def is_forward(subject: str, body: str = "", *, reply: bool = True) -> bool:
    """Tell whether a message passes on another one.

    Either ``subject`` says so (``Fwd:``, ``FW:``, ``WG:``, also behind a tag such as
    ``[EXTERNAL]``), or ``body`` has the line that mail programs put above a forwarded
    message. Inside a quoted reply that line does not count. For ``reply`` see
    :func:`strip_quoted`.
    """
    if _FORWARD_SUBJECT.match(subject):
        return True
    if any(_FORWARD_MARKER.match(line) for line in _own_lines(body, False, reply)):
        return True
    return not reply and _quotes_a_forward(body)


def _reply_heading(lines: list[str], index: int) -> tuple[int, str]:
    """Return how many lines the "On ... wrote:" heading at ``lines[index]`` has, and its text.

    The number is 0 if there is no such heading.
    """
    heading = lines[index].strip()
    if not _REPLY_HEADER_START.match(heading):
        return 0, ""
    for count in range(1, _REPLY_HEADER_LINES + 1):
        if _REPLY_HEADER.match(heading) or _FOREIGN_REPLY_HEADER.match(heading):
            wrapped = count > 1
            if wrapped and (
                _SENTENCE_INSIDE.search(heading) or not _SENT_OR_ADDRESS.search(heading)
            ):
                return 0, ""
            return count, heading
        more = lines[index + count].strip() if index + count < len(lines) else ""
        if not more:
            break
        heading = f"{heading} {more}"
    return 0, ""


def _unquoted(line: str) -> tuple[int, str]:
    """Return how deep ``line`` is quoted, and its text without the quote marks."""
    marks = _QUOTE_MARKS.match(line)
    return (marks[0].count(">"), line[marks.end() :].rstrip()) if marks else (0, line.rstrip())


def _quotes_a_forward(body: str) -> bool:
    """Tell whether a quote in ``body`` starts with the line above a forwarded message.

    Apple Mail marks the whole forwarded message with ``>``, that line included.
    Below an "On ... wrote:" line the same text is a reply to a forward.
    """
    above = [""] * _REPLY_HEADER_LINES  # the last lines that are not blank, without quote marks
    quoted = False  # is the last of them quoted?
    for line in body.replace("\r\n", "\n").split("\n"):
        depth, text = _unquoted(line)
        text = text.strip()
        if not text:
            continue
        if depth and not quoted:
            # A mail program may wrap the "On ... wrote:" line.
            if any(
                _reply_heading(above[start:], 0)[0] == len(above) - start
                for start in range(len(above))
            ):
                return False
            if _FORWARD_MARKER.match(text):
                return True
        above = [*above[1:], text]
        quoted = depth > 0
    return False


def _next_text(lines: list[str], index: int) -> str:
    """Return the first line after ``lines[index]`` that is not blank, or ``""``."""
    return next((lines[n] for n in range(index + 1, len(lines)) if lines[n].strip()), "")


def _starts_header_block(lines: list[str], index: int) -> bool:
    """Tell whether the header of an earlier message starts at ``lines[index]``."""
    first = _HEADER_LINE.match(lines[index])
    if not first or first[1].lower() not in _SENDER_LABELS or not first[2].strip():
        return False
    dated = False
    after_header = True
    for line in lines[index + 1 : index + _HEADER_BLOCK_LINES]:
        if not line.strip():  # some programs leave a blank line between the headers
            after_header = False
            continue
        header = _HEADER_LINE.match(line)
        if header:
            label = header[1].lower()
            if label in _SUBJECT_LABELS:
                return dated
            dated = dated or label in _DATE_LABELS
        elif not (after_header and ("@" in line or ";" in line)):  # a long list of recipients
            return False
        after_header = True
    return False


def _own_lines(body: str, stop_at_signature: bool, reply: bool) -> list[str]:
    """Return the lines the sender wrote, without quoted earlier messages."""
    kept: list[str] = []
    lines = body.replace("\r\n", "\n").split("\n")
    wrote_something = False
    heading_end = 0
    for index, line in enumerate(lines):
        if index < heading_end:
            continue
        stripped = line.rstrip()
        if stop_at_signature and stripped == "--":
            break
        if _ORIGINAL_MESSAGE.match(stripped):
            break
        count, heading = _reply_heading(lines, index)
        if count:
            following = _next_text(lines, index + count - 1)
            if following.lstrip().startswith(">"):
                # The quote is marked line by line, so text below it (a reply
                # written under the quote) is still the sender's own.
                heading_end = index + count
                continue
            # A heading in another language and the next sign are less certain. With
            # nothing above them, what follows is the message itself.
            if wrote_something if heading[:3] != "On " else _SENT_OR_ADDRESS.search(heading):
                break
        if reply and wrote_something and _starts_header_block(lines, index):
            break
        if _OUTLOOK_RULE.match(stripped):
            following = _next_text(lines, index)
            if _OUTLOOK_FROM.match(following):
                break
        escaped = _MBOX_ESCAPED_FROM.match(stripped)
        if escaped:
            kept.append(escaped[1])  # the sender's own words, not a quote
            wrote_something = True
            continue
        if stripped.lstrip().startswith(">"):
            continue
        kept.append(stripped)
        wrote_something = wrote_something or bool(stripped)
    return kept


def _starts_earlier_message(lines: list[str], index: int) -> bool:
    """Tell whether ``lines[index]``, without quote marks, is a heading of an earlier message."""
    if _FORWARD_MARKER.match(lines[index]) or _ORIGINAL_MESSAGE.match(lines[index]):
        return True
    return _reply_heading(lines, index)[0] > 0 or _starts_header_block(lines, index)


def _whole_lines(body: str, drop_signatures: bool) -> list[str]:
    """Return the lines of a forward, without quote marks.

    The sender's signature can stand above the forwarded message, so a dropped
    signature ends where that message starts. It also ends where the quote marks
    change: one level deeper is an earlier message, one less is a later one.
    """
    kept: list[str] = []
    unquoted = [_unquoted(line) for line in body.replace("\r\n", "\n").split("\n")]
    lines = [text for _, text in unquoted]
    signature: int | None = None  # how deep the signature is quoted that is being dropped
    for index, (depth, text) in enumerate(unquoted):
        if drop_signatures and text == "--":
            signature = depth
        elif signature is not None and text:
            if depth != signature or _starts_earlier_message(lines, index):
                signature = None
        if signature is None:
            kept.append(text)
    return kept


def clean_body(body: str, *, forwarded: bool = False, reply: bool = True) -> str:
    """Drop quoted replies and the signature block from ``body``.

    ``forwarded`` and ``reply`` are explained at :func:`strip_quoted`.
    """
    if forwarded:
        return "\n".join(_whole_lines(body, drop_signatures=True)).strip()
    return "\n".join(_own_lines(body, True, reply)).strip()


def strip_quoted(body: str, *, forwarded: bool = False, reply: bool = True) -> str:
    """Drop quoted replies from ``body`` and keep everything else.

    Unlike :func:`clean_body` the text under a ``--`` line stays: the footer of
    a newsletter is often what identifies it.

    With ``forwarded`` the earlier message is kept, because there it is the
    content; only the quote marks go. ``reply`` says that the message answers
    another one. Only then is a bare block of "From:", "Sent:" and "Subject:" lines
    the start of a quote: elsewhere it can be a form, such as a website enquiry.
    """
    if forwarded:
        return "\n".join(_whole_lines(body, drop_signatures=False)).strip()
    return "\n".join(_own_lines(body, False, reply)).strip()


def split_sentences(body: str) -> list[str]:
    """Split ``body`` into sentences, keeping bullet points separate."""
    sentences: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body):
        buffer: list[str] = []
        chunks: list[str] = []
        for line in paragraph.split("\n"):
            if _BULLET.match(line):
                if buffer:
                    chunks.append(" ".join(buffer))
                    buffer = []
                chunks.append(_BULLET.sub("", line))
            elif line.strip():
                buffer.append(line.strip())
        if buffer:
            chunks.append(" ".join(buffer))
        for chunk in chunks:
            sentences.extend(s.strip() for s in _SENTENCE_END.split(chunk) if s.strip())
    return sentences


def extract_action_items(
    body: str, limit: int = 5, *, forwarded: bool = False, reply: bool = True
) -> list[str]:
    """Return sentences that read like a request or an obligation.

    Quoted replies are left out, unless ``forwarded`` says that the earlier
    message is what the sender passes on. For ``reply`` see :func:`strip_quoted`.

    This is a keyword heuristic, not language understanding: it looks for
    phrases such as "please", "could you", "we need" or "action required".
    """
    items: list[str] = []
    for sentence in split_sentences(clean_body(body, forwarded=forwarded, reply=reply)):
        if _NOT_ACTIONS.search(sentence):
            continue
        if not _ACTION_PATTERNS.search(_NEGATED_NEED.sub(" ", sentence)):
            continue
        text = " ".join(sentence.split())
        if len(text) > 200:
            text = text[:197].rstrip() + "..."
        if text not in items:
            items.append(text)
        if len(items) >= limit:
            break
    return items


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_yearless(month: int, day: int, reference: date | None) -> date | None:
    if reference is None:
        return None
    # The previous year matters in January: "30 Dec" was a few days ago.
    for year in (reference.year - 1, reference.year, reference.year + 1):
        candidate = _safe_date(year, month, day)
        if candidate and (reference - candidate).days <= _PAST_TOLERANCE_DAYS:
            return candidate
    return None


def _shift(reference: date, days: int) -> date | None:
    try:
        return reference + timedelta(days=days)
    except OverflowError:
        return None


def extract_dates(text: str, reference: date | None = None) -> list[DateMention]:
    """Find dates in ``text``.

    Recognised forms: ``2026-01-15``, ``15 January 2026``, ``January 15, 2026``,
    the same without a year, ``today``/``tomorrow`` and weekday names.
    Yearless and relative forms are resolved against ``reference`` (normally
    the date the message was sent) and skipped when it is ``None``. A weekday
    name means its next occurrence strictly after ``reference``, except next to
    a full date ("Tuesday, 5 January"), where it is part of that date.
    """
    return unique_dates(mention for _, mention in _find_dates(text, reference))


def extract_due_dates(text: str, reference: date | None = None) -> list[DateMention]:
    """Return the dates in ``text`` that directly follow wording like "by" or "due".

    A heuristic, like :func:`extract_action_items`: other dates are left out
    because most of them (meetings, past events) are not deadlines.
    """
    return unique_dates(
        mention
        for start, mention in _find_dates(text, reference)
        if _DUE_BEFORE.search(text[max(0, start - _DUE_CONTEXT_CHARS) : start])
    )


def unique_dates(mentions: Iterable[DateMention]) -> list[DateMention]:
    """Keep the first mention of each date."""
    first: dict[date, DateMention] = {}
    for mention in mentions:
        first.setdefault(mention.date, mention)
    return list(first.values())


def _may_is_a_verb(word: str, ordinal: str, text: str, end: int | None) -> bool:
    """Tell whether a yearless "5 may" / "may 5" is the verb, not the month.

    The month needs a capital letter or an ordinal ("5th may"), and "5 May"
    must not run on into a verb phrase ("5 May be too late").
    """
    if word.lower() != "may":
        return False
    if end is not None and _MAY_AS_VERB.match(text, end):
        return True
    return word[0].islower() and not ordinal


def _find_dates(text: str, reference: date | None) -> list[tuple[int, DateMention]]:
    """Return every date in ``text`` with its position, in reading order."""
    found: list[tuple[int, int, str, date]] = []
    covered = bytearray(len(text))  # marks characters that already belong to a date

    def add(match: re.Match[str], value: date | None) -> None:
        start, end = match.span()
        if value is not None and not any(covered[start:end]):
            covered[start:end] = b"\x01" * (end - start)
            found.append((start, end, match.group(0).strip(" ,."), value))

    for match in _ISO_DATE.finditer(text):
        add(match, _safe_date(int(match[1]), int(match[2]), int(match[3])))

    for match in _DAY_MONTH.finditer(text):
        month = _MONTHS[match[3].lower()]
        if match[4]:
            add(match, _safe_date(int(match[4]), month, int(match[1])))
        elif not _may_is_a_verb(match[3], match[2], text, match.end()):
            add(match, _resolve_yearless(month, int(match[1]), reference))

    for match in _MONTH_DAY.finditer(text):
        month = _MONTHS[match[1].lower()]
        if match[4]:
            add(match, _safe_date(int(match[4]), month, int(match[2])))
        elif not _may_is_a_verb(match[1], match[3], text, None):
            add(match, _resolve_yearless(month, int(match[2]), reference))

    if reference is not None:
        starts = {start for start, _, _, _ in found}
        ends = {end: value for _, end, _, value in found}
        for match in _RELATIVE.finditer(text):
            add(match, _shift(reference, 1 if match[1].lower() == "tomorrow" else 0))
        for match in _WEEKDAY.finditer(text):
            target = _WEEKDAYS.index(match[1].lower())
            gap = _DATE_GAP.match(text, match.end())
            if gap and gap.end() in starts:
                continue  # "Tuesday, 5 January"
            before = text[max(0, match.start() - 3) : match.start()]
            previous = ends.get(match.start() - len(before) + len(before.rstrip(" ,(")))
            if previous is not None and previous.weekday() == target:
                continue  # "5 January (Tuesday)"
            add(match, _shift(reference, (target - reference.weekday()) % 7 or 7))

    return [(start, DateMention(text=raw, date=value)) for start, _, raw, value in sorted(found)]
