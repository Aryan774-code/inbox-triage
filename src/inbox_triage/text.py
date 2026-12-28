"""Make untrusted text safe to show on one line of a terminal, Markdown or HTML."""

from __future__ import annotations

import unicodedata

# Characters that reorder the text around them, so "gpj.exe" can read "exe.jpg".
_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_DROPPED_CATEGORIES = {"Cc", "Cs"}  # control characters (ESC, NUL, ...) and surrogates


def clean_inline(text: str) -> str:
    """Drop control, bidi-override and surrogate characters, then collapse whitespace."""
    kept = "".join(
        c
        for c in text
        if c.isspace()
        or (c not in _BIDI_CONTROLS and unicodedata.category(c) not in _DROPPED_CATEGORIES)
    )
    return " ".join(kept.split())
