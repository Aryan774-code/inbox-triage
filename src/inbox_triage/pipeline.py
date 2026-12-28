"""Glue: classify each message, extract details, apply priority bonuses."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from inbox_triage.classifier import Classifier
from inbox_triage.extract import (
    clean_body,
    extract_action_items,
    extract_dates,
    extract_due_dates,
)
from inbox_triage.models import DateMention, Email, TriageResult
from inbox_triage.parser import ErrorHandler
from inbox_triage.rules import RuleSet, clamp_priority


def _bonus(
    ruleset: RuleSet, action_items: list[str], dates: list[DateMention], sent: date | None
) -> tuple[int, list[str]]:
    """Return the priority bonus for extracted details, with its reasons."""
    bonus = 0
    reasons: list[str] = []
    if action_items:
        points = min(len(action_items) * ruleset.action_item_bonus, ruleset.action_item_bonus_cap)
        if points:
            bonus += points
            reasons.append(f"+{points} priority: {len(action_items)} action item(s)")
    if sent is not None and ruleset.deadline_bonus:
        near = [
            d for d in dates if 0 <= (d.date - sent).days <= ruleset.deadline_window_days
        ]
        if near:
            bonus += ruleset.deadline_bonus
            reasons.append(
                f"+{ruleset.deadline_bonus} priority: date within "
                f"{ruleset.deadline_window_days} day(s) of sending ({near[0].date.isoformat()})"
            )
    return bonus, reasons


def triage_email(email: Email, classifier: Classifier, ruleset: RuleSet) -> TriageResult:
    """Run the full triage for one message."""
    classification = classifier.classify(email)
    found = ruleset.override_for(email)
    if found and found.override.category and classification.category != found.override.category:
        # RuleClassifier has done this already; other classifiers have not.
        classification.category = found.override.category
        classification.reasons.append(found.reason(f"category '{classification.category}'"))
    sent = email.date.date() if email.date else None
    action_items = extract_action_items(email.body)
    dates = extract_dates(f"{email.subject}\n{email.body}", reference=sent)

    wants_details = classification.category not in ruleset.no_bonus_categories
    if classification.source == "rules" and wants_details:
        bonus, reasons = _bonus(ruleset, action_items, dates, sent)
        classification.priority = clamp_priority(classification.priority + bonus)
        classification.reasons.extend(reasons)

    # Last, so a negative adjustment is not cancelled out by the bonuses.
    if found and found.override.priority:
        points = found.override.priority
        classification.priority = clamp_priority(classification.priority + points)
        classification.reasons.append(found.reason(f"{points:+d} priority"))

    due_dates = (
        extract_due_dates(f"{email.subject}\n{clean_body(email.body)}", reference=sent)
        if wants_details
        else []
    )
    return TriageResult(
        email=email,
        classification=classification,
        action_items=action_items,
        dates=dates,
        due_dates=due_dates,
    )


def triage(
    emails: Iterable[Email],
    classifier: Classifier,
    ruleset: RuleSet,
    on_error: ErrorHandler | None = None,
) -> list[TriageResult]:
    """Triage every message and sort by priority, highest first.

    With ``on_error``, a message that fails is reported and left out.
    """
    results: list[TriageResult] = []
    for email in emails:
        try:
            results.append(triage_email(email, classifier, ruleset))
        except Exception as exc:
            if on_error is None:
                raise
            on_error(email.source, exc)
    results.sort(
        key=lambda r: (
            -r.classification.priority,
            r.email.sent_timestamp,
            r.email.subject.lower(),
        )
    )
    return results
