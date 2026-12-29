"""The supported way to use inbox-triage from another Python program.

    from inbox_triage import triage_path

    digest = triage_path("samples")
    for message in digest["messages"]:
        print(message["priority"], message["category"], message["subject"])

The dictionary returned is the JSON digest described in ``docs/integration.md``.
"""

from __future__ import annotations

from datetime import date
from os import PathLike
from pathlib import Path
from typing import Any

from inbox_triage.classifier import Classifier
from inbox_triage.digest import build_digest
from inbox_triage.parser import DEFAULT_MAX_MESSAGE_BYTES, load_path
from inbox_triage.pipeline import collapse_duplicates, triage
from inbox_triage.rules import RuleClassifier, RuleSet, load_rules
from inbox_triage.text import clean_inline


def triage_path(
    path: str | PathLike[str],
    *,
    rules: str | PathLike[str] | RuleSet | None = None,
    digest_date: date | None = None,
    max_message_bytes: int | None = DEFAULT_MAX_MESSAGE_BYTES,
    classifier: Classifier | None = None,
) -> dict[str, Any]:
    """Triage the mail in ``path`` and return the digest as a dictionary.

    ``path`` is a ``.eml`` file, an mbox file, a Maildir folder or a directory
    of them. ``rules`` is a TOML rules file or a loaded
    :class:`~inbox_triage.rules.RuleSet` (default: the built-in rules).
    ``digest_date`` is the day due dates are compared with (default: today).
    ``classifier`` replaces the rule engine; nothing is sent anywhere unless
    you pass a classifier that does so.

    A message that cannot be read, or is larger than ``max_message_bytes``, is
    listed under ``"skipped"`` and ``"partial"`` is then true. Nothing is
    written to disk or printed. Raises :class:`FileNotFoundError` when ``path``
    does not exist and :class:`~inbox_triage.rules.RuleConfigError` (a
    ``ValueError``) for an invalid rules file. A path that holds no message
    gives a digest with ``"total": 0``.
    """
    source = Path(path)
    ruleset = rules if isinstance(rules, RuleSet) else load_rules(Path(rules) if rules else None)
    skipped: list[tuple[str, str]] = []

    def on_error(where: str, exc: Exception) -> None:
        skipped.append((where, clean_inline(f"{type(exc).__name__}: {exc}")))

    emails, duplicates = collapse_duplicates(load_path(source, on_error, max_message_bytes))
    results = triage(emails, classifier or RuleClassifier(ruleset), ruleset, on_error)
    return build_digest(
        results,
        generated_on=digest_date or date.today(),
        source=source.as_posix(),
        skipped=skipped,
        duplicates=duplicates,
    )
