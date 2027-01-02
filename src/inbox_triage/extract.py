"""Heuristic extraction of action items and dates from a message body."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from itertools import groupby, pairwise
from typing import NamedTuple

from inbox_triage.models import DateMention

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# "sat", "sun", "wed" and "mon" are also words, so a short name is only ever read as a part
# of the date behind it ("Fri 15 Jan"), never as a day of its own.
_SHORT_WEEKDAYS = r"mon|tues?|weds?|thu(?:rs?)?|fri|sat|sun"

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
# "17.30" is a time only behind one of these words, and only with minutes that are not a
# month or a usual version: "v2.5 May", "EUR 17.30" and "section 4.12" are something else.
_DOTTED_TIME = r"(?:0?[1-9]|1\d|2[0-3]|00)\.(?:00|15|[2-5][05])"
# Here the day comes after the month: "by 17.30 Jan 15" is not the 30th.
_DOTTED_TIME_MONTH_DAY = re.compile(
    rf"\b(?:by|before|than|at|until|till)\s+{_DOTTED_TIME}(?<=(\d\d))"
    rf"\s+(?:{_MONTH_RE})\b\.?\s+\d{{1,2}}{_ORDINAL}\b(?!:\d)",
    re.IGNORECASE,
)
# "may" is also a verb: "the top 5 may be wrong", "Reply before 5 May be too late".
_MAY_AS_VERB = re.compile(
    r"\s+(?:be|have|not|need|want|also|well|still|take|cause|require|apply|vary)\b", re.IGNORECASE
)
_RELATIVE = re.compile(r"\b(today|tonight|tomorrow)\b", re.IGNORECASE)
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b", re.IGNORECASE)

# What may stand between a weekday name and the date it belongs to.
_DATE_GAP = re.compile(r"[\s,.]*(?:the\s+)?", re.IGNORECASE)
# The same with more in between: "Friday (15 January)", "Friday - 15 January", "Monday
# morning, 11 January", "Fri. 15 Jan". That can also be two days, so it counts only if the
# date falls on that weekday. A dash at the start of a line is a bullet point.
_WEEKDAY_NAME = re.compile(
    rf"\b(?:(?:{'|'.join(_WEEKDAYS)})\b|(?:{_SHORT_WEEKDAYS})\b\.?)", re.IGNORECASE
)
_SHORT_WEEKDAY_GAP = re.compile(rf"\b(?:{_SHORT_WEEKDAYS})[\s,]+(?:the\s+)?", re.IGNORECASE)
_LOOSE_DATE_GAP = re.compile(
    r"(?:,?\s+(?:at\s+|by\s+)?(?:(?:early\s+|late\s+)?(?:morning|afternoon|evening|night)"
    r"|noon|midday|midnight|eod|cob|end of day|close of business|(?:of\s+)?next\s+week"
    r"|\d{1,2}[:.]\d{2}(?:\s?[ap]m)?|\d{1,2}\s?[ap]m)\b)*"
    r"(?:[^\S\n]*[-\u2013\u2014]+|[\s,]*[(\[]?)\s*(?:the\s+)?",
    re.IGNORECASE,
)

# Wording directly before a date that makes it a due date, as in "by Friday",
# "due date: 15 January" or "expires on 2026-12-30".
_DUE_BEFORE = re.compile(
    r"\b(?:by|before|no later than|due(?:\s+date)?|deadline|expir(?:es?|ing|y)(?:\s+date)?)\b"
    r"(?:[\s:,]+(?:is|on|by|the|this|next|end|of|day|close|business|eod|cob|noon|midnight|at"
    rf"|\d{{1,2}}(?::\d{{2}})?(?:\s?[ap]m)?|{'|'.join(_WEEKDAYS)}"
    r"|\d{1,2}\.\d{2}\s?[ap]m"
    rf"|(?:(?<=\bby\s)|(?<=\bat\s)|(?<=\bthan\s)|(?<=\bbefore\s)){_DOTTED_TIME})\b)*[\s:,]*$",
    re.IGNORECASE,
)
# "The price rose by 17.30 on Friday" names an amount, not a time.
_CHANGED_BY = re.compile(
    r"\b(?:(?:go|goes|gone|went|is|are|was|were|been)\s+(?:up|down)|short|rose|ris(?:e|es|en|ing)"
    r"|f[ae]ll(?:s|en|ing)?|gr[eo]w(?:s|n|ing)?|dropped|(?:increas|decreas|reduc|rais|lower|exceed|cut)\w*)"
    rf"\s+by\s+{_DOTTED_TIME}(?!\s?[ap]m)\b",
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
_RECIPIENT_LABELS = {"to", "cc", "bcc", "an", "à", "a", "para", "aan"}
_HEADER_BLOCK_LINES = 30
# In a forward the earlier message is the content, not a quote.
# The prefix may stand behind tags that mail servers add, such as "[EXTERNAL]".
_SUBJECT_TAGS = r"^\s*(?:\[[^\]]*\]\s*)*"
_FORWARD_SUBJECT = re.compile(
    _SUBJECT_TAGS + r"(?:fwd?|wg|tr|rv|enc|i|doorst)\s*:", re.IGNORECASE
)
# The line mail programs put above it: "---------- Forwarded message ---------" or
# "Begin forwarded message:", in the languages of the reply headers. Yahoo Mail goes on in
# the same line: "----- Forwarded message ----- From: ... To: ... Sent: ... Subject: ...".
_FORWARD_WORDS = (
    r"(?:forwarded message|weitergeleiteten? nachricht|message (?:transféré|transmis)"
    r"|mensaje reenviado|mensagem (?:re)?encaminhada|messaggio inoltrato|doorgestuurd bericht)"
)
_FORWARD_MARKER = re.compile(
    rf"^\s*(?:-{{2,}}\s*{_FORWARD_WORDS}\s*-{{2,}}(?:\s*(?:From|Von|De|Da|Van)\s*:.*)?"
    rf"|(?:begin|anfang der|début du|inicio del|início da|inizio(?: del)?)\s+{_FORWARD_WORDS}\s*:)\s*$",
    re.IGNORECASE,
)
# The same with dashes, whatever follows it.
_EARLIER_MESSAGE = re.compile(
    rf"^\s*(?:-{{2,}}\s*(?:{_FORWARD_WORDS}|Original Message)\s*-{{2,}})", re.IGNORECASE
)
# "28.12.2026" is the 28th of December wherever dates are written with dots.
_DOTTED_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(20\d\d|\d\d)(?!\.?\d)")
# "Re:" and its German, Dutch, Portuguese and Italian forms.
_REPLY_SUBJECT = re.compile(
    _SUBJECT_TAGS + r"(?:re|aw|antw|res|r|rif)\s*(?:[\[(]\d+[\])]\s*)?:", re.IGNORECASE
)
# Text that programs and companies put below a message, sometimes as a part of its own.
_FOOTER_TEXT = re.compile(
    r"\bunsubscribe\b|\bmailing list[^\S\n]*$|\bintended recipient"
    r"|\byou(?:['\u2019]re| are| have)? receiv(?:ed|ing) this (?:e-?mail|mail|message)\b"
    r"|\bconsider the environment\b|\bbefore (?:you )?print(?:ing)? this (?:e-?mail|mail|message)\b"
    r"|\bvirus-free\b|\b(?:checked|scanned) (?:for|by)\b",
    re.IGNORECASE | re.MULTILINE,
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
    if any(_FORWARD_MARKER.match(line) for line in _own_lines(body, reply).values()):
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


def _lines(body: str) -> list[str]:
    return body.replace("\r\n", "\n").split("\n")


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
    for line in _lines(body):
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


def _footer_parts(lines: list[str], part_lines: Sequence[int]) -> dict[int, bool]:
    """Tell for the first line of each later part whether the part is only a footer.

    There is no request and no due date above the words of a footer then.
    """
    parts: dict[int, bool] = {}
    for start, end in pairwise([*part_lines, len(lines)]):
        text = "\n".join(lines[start:end])
        footer = _FOOTER_TEXT.search(text)
        above = text[: max(text.rfind("\n\n", 0, footer.start()), 0)] if footer else ""
        parts[start] = footer is not None and not (
            _ACTION_PATTERNS.search(above) or extract_due_dates(above, date(2000, 1, 1))
        )
    return parts


def _own_lines(
    body: str, reply: bool, *, drop_signatures: bool = False, part_lines: Sequence[int] = ()
) -> dict[int, str]:
    """Return the lines the sender wrote, by number, without quoted earlier messages.

    A dropped signature ends with its part of the message, but the footers in later parts
    go with it. ``part_lines`` has the numbers of the lines where those parts start.
    """
    kept: dict[int, str] = {}
    lines = _lines(body)
    wrote_something = False
    heading_end = 0
    footers = _footer_parts(lines, part_lines) if drop_signatures else {}
    signed = signature = False
    for index, line in enumerate(lines):
        if signed and index in footers:
            signature = footers[index]
        if index < heading_end:
            continue
        stripped = line.rstrip()
        if drop_signatures and stripped == "--":
            signed = signature = wrote_something = True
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
        if signature:  # a quote that starts below it still goes on in the next part
            if index + 1 in footers:  # the blank line between two parts
                kept[index] = ""
            continue
        escaped = _MBOX_ESCAPED_FROM.match(stripped)
        if escaped:
            kept[index] = escaped[1]  # the sender's own words, not a quote
            wrote_something = True
            continue
        if stripped.lstrip().startswith(">"):
            continue
        kept[index] = stripped
        wrote_something = wrote_something or bool(stripped)
    return kept


def _starts_earlier_message(lines: list[str], index: int) -> bool:
    """Tell whether ``lines[index]``, without quote marks, is a heading of an earlier message."""
    if _FORWARD_MARKER.match(lines[index]) or _EARLIER_MESSAGE.match(lines[index]):
        return True
    return _reply_heading(lines, index)[0] > 0 or _starts_header_block(lines, index)


def _whole_lines(
    unquoted: list[tuple[int, str]], drop_signatures: bool, part_lines: Sequence[int] = ()
) -> list[int]:
    """Return the numbers of the lines of a forward that are read.

    The sender's signature can stand above the forwarded message, so a dropped
    signature ends where that message starts. It also ends where the quote marks
    change: one level deeper is an earlier message, one less is a later one. And it ends
    with its part of the message, as in :func:`_own_lines`.
    """
    kept: list[int] = []
    lines = [text for _, text in unquoted]
    footers = _footer_parts(lines, part_lines) if drop_signatures else {}
    signed: int | None = None  # how deep the last signature is quoted
    signature = False  # is it being dropped?
    for index, (depth, text) in enumerate(unquoted):
        if signed is not None and index in footers:
            signature = footers[index]
        if drop_signatures and text == "--":
            signed, signature = depth, True
        elif signed is not None and text:
            if depth != signed or _starts_earlier_message(lines, index):
                signed, signature = None, False
        if not signature or index + 1 in footers:  # with the blank line between two parts
            kept.append(index)
    return kept


def _whole_text(body: str, drop_signatures: bool, part_lines: Sequence[int] = ()) -> str:
    """Return the text of a forward, without quote marks."""
    unquoted = [_unquoted(line) for line in _lines(body)]
    return "\n".join(unquoted[i][1] for i in _whole_lines(unquoted, drop_signatures, part_lines)).strip()


def clean_body(
    body: str,
    *,
    forwarded: bool = False,
    reply: bool = True,
    part_lines: Sequence[int] = (),
) -> str:
    """Drop quoted replies and the signature block from ``body``.

    ``forwarded`` and ``reply`` are explained at :func:`strip_quoted`. ``part_lines`` is
    :attr:`inbox_triage.models.Email.part_lines`: a signature ends with its part.
    """
    if forwarded:
        return _whole_text(body, drop_signatures=True, part_lines=part_lines)
    own = _own_lines(body, reply, drop_signatures=True, part_lines=part_lines)
    return "\n".join(own.values()).strip()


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
        return _whole_text(body, drop_signatures=False)
    return "\n".join(_own_lines(body, reply).values()).strip()


def split_sentences(body: str) -> list[str]:
    """Split ``body`` into sentences, keeping bullet points and the heading of a forward separate."""
    sentences: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body):
        buffer: list[str] = []
        chunks: list[str] = []
        for line in paragraph.split("\n"):
            # The heading of a forward is not a part of the text around it.
            heading = _FORWARD_MARKER.match(line)
            if heading or _BULLET.match(line):
                if buffer:
                    chunks.append(" ".join(buffer))
                    buffer = []
                chunks.append(line.strip() if heading else _BULLET.sub("", line))
            elif line.strip():
                buffer.append(line.strip())
        if buffer:
            chunks.append(" ".join(buffer))
        for chunk in chunks:
            sentences.extend(s.strip() for s in _SENTENCE_END.split(chunk) if s.strip())
    return sentences


def extract_action_items(
    body: str,
    limit: int = 5,
    *,
    forwarded: bool = False,
    reply: bool = True,
    part_lines: Sequence[int] = (),
) -> list[str]:
    """Return sentences that read like a request or an obligation.

    Quoted replies are left out, unless ``forwarded`` says that the earlier
    message is what the sender passes on. For ``reply`` see :func:`strip_quoted`, for
    ``part_lines`` :func:`clean_body`.

    This is a keyword heuristic, not language understanding: it looks for
    phrases such as "please", "could you", "we need" or "action required".
    """
    items: list[str] = []
    cleaned = clean_body(body, forwarded=forwarded, reply=reply, part_lines=part_lines)
    for sentence in split_sentences(cleaned):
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


def extract_dates(
    text: str, reference: date | None = None, *, relative: bool = True
) -> list[DateMention]:
    """Find dates in ``text``.

    Recognised forms: ``2026-01-15``, ``15 January 2026``, ``January 15, 2026``,
    the same without a year, ``today``/``tomorrow`` and weekday names.
    Yearless and relative forms are resolved against ``reference`` (normally
    the date the message was sent) and skipped when it is ``None``. A weekday
    name means its next occurrence strictly after ``reference``, except next to
    a full date ("Tuesday, 5 January", "Tuesday (5 January)"), where it is part of
    that date. Short names ("Tue 5 January") count only there. With
    ``relative=False`` relative words and weekday names are skipped.
    """
    return unique_dates(mention for _, _, mention in _find_dates(text, reference, relative))


def extract_due_dates(
    text: str, reference: date | None = None, *, relative: bool = True
) -> list[DateMention]:
    """Return the dates in ``text`` that directly follow wording like "by" or "due".

    A heuristic, like :func:`extract_action_items`: other dates are left out
    because most of them (meetings, past events) are not deadlines.
    """
    return unique_dates(
        mention
        for start, weekday, mention in _find_dates(text, reference, relative)
        if _is_due(text, start) or (weekday < start and _is_due(text, weekday))
    )


def _is_due(text: str, start: int) -> bool:
    before = text[max(0, start - _DUE_CONTEXT_CHARS) : start]
    return _DUE_BEFORE.search(_CHANGED_BY.sub(" ", before)) is not None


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


def _find_dates(
    text: str, reference: date | None, relative: bool
) -> list[tuple[int, int, DateMention]]:
    """Return every date in ``text``, in reading order.

    With each comes its position, and that of the weekday name in front of it if it has one.
    """
    found: list[tuple[int, int, str, date]] = []
    covered = bytearray(len(text))  # marks characters that already belong to a date

    def add(match: re.Match[str], value: date | None) -> None:
        start, end = match.span()
        if value is not None and not any(covered[start:end]):
            covered[start:end] = b"\x01" * (end - start)
            found.append((start, end, match.group(0).strip(" ,."), value))

    for match in _ISO_DATE.finditer(text):
        add(match, _safe_date(int(match[1]), int(match[2]), int(match[3])))

    minutes = {match.start(1) for match in _DOTTED_TIME_MONTH_DAY.finditer(text)}
    for match in _DAY_MONTH.finditer(text):
        if match.start() in minutes:
            continue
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

    starts = {start: value for start, _, _, value in found}
    weekdays: dict[int, int] = {}  # where a date starts, and the weekday name that belongs to it
    for match in _WEEKDAY_NAME.finditer(text):
        gap = _LOOSE_DATE_GAP.match(text, match.end())
        value = starts.get(gap.end()) if gap and gap[0].count("\n") < 2 else None
        if gap is None or value is None:
            continue
        if _WEEKDAYS[value.weekday()].startswith(
            match[0].lower()[:3]
        ) or _SHORT_WEEKDAY_GAP.fullmatch(text, match.start(), gap.end()):
            weekdays[gap.end()] = match.start()
    named = set(weekdays.values())

    if reference is not None and relative:
        ends = {end: value for _, end, _, value in found}
        for match in _RELATIVE.finditer(text):
            add(match, _shift(reference, 1 if match[1].lower() == "tomorrow" else 0))
        for match in _WEEKDAY.finditer(text):
            target = _WEEKDAYS.index(match[1].lower())
            gap = _DATE_GAP.match(text, match.end())
            if (gap and gap.end() in starts) or match.start() in named:
                continue  # "Tuesday, 5 January"
            before = text[max(0, match.start() - 3) : match.start()]
            previous = ends.get(match.start() - len(before) + len(before.rstrip(" ,(")))
            if previous is not None and previous.weekday() == target:
                continue  # "5 January (Tuesday)"
            add(match, _shift(reference, (target - reference.weekday()) % 7 or 7))

    return [
        (start, weekdays.get(start, start), DateMention(text=raw, date=value))
        for start, _, raw, value in sorted(found)
    ]


# --- which day a text was written ------------------------------------------------------


class DatedText(NamedTuple):
    """A text and the day that "tomorrow" and "Friday" in it are counted from.

    Without ``relative`` that day is not known: such words are left out, and only dates
    without a year are still read by ``reference``.
    """

    text: str
    reference: date | None
    relative: bool = True


def _full_date(text: str) -> date | None:
    """Return the first date in ``text`` that has a year."""
    for mention in extract_dates(text):
        return mention.date
    dotted = _DOTTED_DATE.search(text)
    if dotted is None:
        return None
    year = int(dotted[3])
    return _safe_date(year if year > 99 else 2000 + year, int(dotted[2]), int(dotted[1]))


def _header_block(lines: list[str], index: int) -> tuple[bool, date | None]:
    """Read the header of an earlier message at or below ``lines[index]``, in any order.

    Returns whether it names a sender, a date and a subject, and the date if it can
    be read.
    """
    sender = dated = subject = False
    day: date | None = None
    after_blank = False
    for line in lines[index : index + _HEADER_BLOCK_LINES]:
        if not line.strip():
            after_blank = True
            continue
        header = _HEADER_LINE.match(line)
        label = header[1].lower() if header else ""
        if label in _SENDER_LABELS:
            if sender:
                break
            sender = True
        elif header and label in _DATE_LABELS:
            if not dated:
                dated, day = True, _full_date(header[2])
        elif label in _SUBJECT_LABELS:
            subject = True
        elif label not in _RECIPIENT_LABELS and (
            after_blank or not (header or "@" in line or ";" in line)
        ):
            break
        after_blank = False
    return sender and dated and subject, day


def _earlier_message(
    unquoted: list[tuple[int, str]], lines: list[str], index: int
) -> tuple[int, int, date | None]:
    """Recognise the heading of an earlier message at ``lines[index]`` in a forward.

    Returns how many lines it has (0: there is none), how deep the message below it is
    quoted, and the day that message was sent, if it can be read.
    """
    count, heading = _reply_heading(lines, index)
    if count:
        day = _full_date(heading)
    elif marker := _EARLIER_MESSAGE.match(lines[index]) or _FORWARD_MARKER.match(lines[index]):
        day = _full_date(lines[index][marker.end() :]) or _header_block(lines, index + 1)[1]
    else:
        label = _HEADER_LINE.match(lines[index])
        if label is None or label[1].lower() not in _SENDER_LABELS:
            return 0, 0, None
        complete, day = _header_block(lines, index)
        if not complete:
            return 0, 0, None
    depth = unquoted[index][0]
    following = (unquoted[i] for i in range(index + max(count, 1), len(unquoted)))
    below = next((d for d, text in following if text), depth)
    if count and below <= depth and not _SENT_OR_ADDRESS.search(heading):
        return 0, 0, None  # "On page 4 the author wrote:"
    return max(count, 1), max(depth, below), day


def _forward_texts(
    body: str, sent: date | None, own: bool, part_lines: Sequence[int] = ()
) -> tuple[list[DatedText], date | None]:
    """Split a forward where the day changes that its text was written.

    Returns the texts, and the day of the first earlier message. With ``own`` quote
    marks and signatures are left out, as :func:`clean_body` does.
    """
    raw = _lines(body)
    unquoted = [_unquoted(line) for line in raw]
    lines = [text for _, text in unquoted]
    unknown = (sent, False)
    # How deep the message is quoted that is being read, and its day; the message around
    # it comes before it. The first is what the sender of the forward wrote.
    messages: list[tuple[int, tuple[date | None, bool]]] = [(0, (sent, True))]
    original: list[date | None] = []
    days: list[tuple[date | None, bool]] = []
    heading_end = 0
    for index, (depth, text) in enumerate(unquoted):
        if text and index >= heading_end:
            while messages[-1][0] > depth:
                messages.pop()
            if messages[-1][0] < depth:  # quoted, with no heading that says from when
                messages.append((depth, unknown))
            count, below, day = _earlier_message(unquoted, lines, index)
            if count:
                messages.append((below, (day, True) if day else unknown))
                original.append(day)
                heading_end = index + count
        days.append(messages[-1][1])
    kept = _whole_lines(unquoted, True, part_lines) if own else range(len(raw))
    texts = [
        DatedText("\n".join(lines[i] if own else raw[i] for i in group), *day)
        for day, group in groupby(kept, key=lambda i: days[i])
    ]
    return texts, original[0] if original else None


def _reply_texts(body: str, sent: date | None, reply: bool) -> list[DatedText]:
    """Split a message that is no forward where the day changes that its text was written.

    What the sender wrote counts from ``sent``, and quoted text from the day in the
    heading above it.
    """
    raw = _lines(body)
    unquoted = [_unquoted(line) for line in raw]
    lines = [text for _, text in unquoted]
    own = _own_lines(body, reply)
    unknown = (sent, False)
    # The day of the quoted message at each depth. It stays when the sender answers between
    # the lines of a quote.
    messages: dict[int, tuple[date | None, bool]] = {}
    days: list[tuple[date | None, bool]] = []
    heading_end = 0
    for index, (depth, text) in enumerate(unquoted):
        if index in own:
            days.append((sent, True))
            continue
        if index < heading_end:
            days.append(days[-1])
            continue
        count, below, day = _earlier_message(unquoted, lines, index) if text else (0, 0, None)
        if count:
            # Deeper marks directly below belong to a still older message.
            level = min(below, depth + 1)
            messages = {d: known for d, known in messages.items() if d < level}
            messages[level] = (day, True) if day else unknown
            heading_end = index + count
            days.append(messages[level])
        else:
            days.append(messages.get(depth, unknown))
    return [
        DatedText("\n".join(raw[i] for i in group), *day)
        for day, group in groupby(range(len(raw)), key=lambda i: days[i])
    ]


def _dated_subject(subject: str, sent: date | None, original: date | None) -> DatedText:
    """Tell from which day the words of a subject count.

    The subject of a reply was written with the first message of the conversation, and
    that day is not known. The subject of a forward was written with the original.
    """
    forward = _FORWARD_SUBJECT.match(subject)
    older = subject[forward.end() :] if forward else subject
    if _REPLY_SUBJECT.match(older) or (forward and _FORWARD_SUBJECT.match(older)):
        return DatedText(subject, sent, relative=False)
    if forward:
        return DatedText(subject, original or sent, relative=original is not None)
    return DatedText(subject, sent)


def dated_texts(
    subject: str,
    body: str,
    sent: date | None,
    *,
    forwarded: bool,
    reply: bool,
    part_lines: Sequence[int] = (),
) -> tuple[list[DatedText], list[DatedText]]:
    """Return the texts of a message with the day each was written.

    The first list has the whole message, the second only what :func:`clean_body` keeps.
    The subject comes first, as a text of its own. For ``part_lines`` see :func:`clean_body`.
    """
    if forwarded:
        whole, original = _forward_texts(body, sent, own=False)
        own, _ = _forward_texts(body, sent, own=True, part_lines=part_lines)
    else:
        whole, original = _reply_texts(body, sent, reply), None
        own = [DatedText(clean_body(body, reply=reply, part_lines=part_lines), sent)]
    first = _dated_subject(subject, sent, original)
    return [first, *whole], [first, *own]
