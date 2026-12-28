"""Heuristic extraction of action items and dates from a message body."""

from __future__ import annotations

import re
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

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH = re.compile(
    rf"\b(\d{{1,2}}){_ORDINAL}\s+({_MONTH_RE})\b\.?(?:,?\s+(\d{{4}})\b)?", re.IGNORECASE
)
_MONTH_DAY = re.compile(
    rf"\b({_MONTH_RE})\b\.?\s+(\d{{1,2}}){_ORDINAL}\b(?:,?\s+(\d{{4}})\b)?", re.IGNORECASE
)
_RELATIVE = re.compile(r"\b(today|tonight|tomorrow)\b", re.IGNORECASE)
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b", re.IGNORECASE)

# A yearless date this far in the past is assumed to mean next year.
_PAST_TOLERANCE_DAYS = 60

_ACTION_PATTERNS = re.compile(
    r"\bplease\b"
    r"|\b(?:can|could|would|will) you\b"
    r"|\b(?:we|i) need\b"
    r"|\bneeds? to\b"
    r"|\byou must\b|\bmust be\b"
    r"|\baction required\b"
    r"|\b(?:remember|don'?t forget|do not forget) to\b"
    r"|\bdeadline\b"
    r"|\bdue (?:on|by)\b"
    r"|^\s*(?:todo|action)\s*:",
    re.IGNORECASE,
)
_NOT_ACTIONS = re.compile(
    r"\bplease find\b|do not reply|don'?t reply|unsubscribe|view (?:this email )?in (?:your )?browser"
    r"|manage your preferences",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)]|\[[ xX]?\])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_REPLY_HEADER = re.compile(r"^On .{5,200} wrote:\s*$")


def clean_body(body: str) -> str:
    """Drop quoted replies and the signature block from ``body``."""
    kept: list[str] = []
    for line in body.replace("\r\n", "\n").split("\n"):
        stripped = line.rstrip()
        if stripped == "--":
            break
        if _REPLY_HEADER.match(stripped):
            break
        if stripped.lstrip().startswith(">"):
            continue
        kept.append(stripped)
    return "\n".join(kept).strip()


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


def extract_action_items(body: str, limit: int = 5) -> list[str]:
    """Return sentences that read like a request or an obligation.

    This is a keyword heuristic, not language understanding: it looks for
    phrases such as "please", "could you", "we need" or "action required".
    """
    items: list[str] = []
    for sentence in split_sentences(clean_body(body)):
        if not _ACTION_PATTERNS.search(sentence) or _NOT_ACTIONS.search(sentence):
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
    candidate = _safe_date(reference.year, month, day)
    if candidate is None:
        return None
    if candidate < reference - timedelta(days=_PAST_TOLERANCE_DAYS):
        return _safe_date(reference.year + 1, month, day)
    return candidate


def extract_dates(text: str, reference: date | None = None) -> list[DateMention]:
    """Find dates in ``text``.

    Recognised forms: ``2026-01-15``, ``15 January 2026``, ``January 15, 2026``,
    the same without a year, ``today``/``tomorrow`` and weekday names.
    Yearless and relative forms are resolved against ``reference`` (normally
    the date the message was sent) and skipped when it is ``None``. A weekday
    name means its next occurrence strictly after ``reference``.
    """
    found: list[tuple[int, int, str, date]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(start < e and s < end for s, e, _, _ in found)

    def add(match: re.Match[str], value: date | None) -> None:
        if value is not None and not overlaps(match.start(), match.end()):
            found.append((match.start(), match.end(), match.group(0).strip(" ,."), value))

    for match in _ISO_DATE.finditer(text):
        add(match, _safe_date(int(match[1]), int(match[2]), int(match[3])))

    for match in _DAY_MONTH.finditer(text):
        month = _MONTHS[match[2].lower()]
        if match[3]:
            add(match, _safe_date(int(match[3]), month, int(match[1])))
        else:
            add(match, _resolve_yearless(month, int(match[1]), reference))

    for match in _MONTH_DAY.finditer(text):
        month = _MONTHS[match[1].lower()]
        if match[3]:
            add(match, _safe_date(int(match[3]), month, int(match[2])))
        else:
            add(match, _resolve_yearless(month, int(match[2]), reference))

    if reference is not None:
        for match in _RELATIVE.finditer(text):
            offset = 1 if match[1].lower() == "tomorrow" else 0
            add(match, reference + timedelta(days=offset))
        for match in _WEEKDAY.finditer(text):
            target = _WEEKDAYS.index(match[1].lower())
            delta = (target - reference.weekday()) % 7 or 7
            add(match, reference + timedelta(days=delta))

    mentions: list[DateMention] = []
    seen: set[date] = set()
    for _, _, raw, value in sorted(found):
        if value not in seen:
            seen.add(value)
            mentions.append(DateMention(text=raw, date=value))
    return mentions
