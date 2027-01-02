"""Glue: classify each message, extract details, apply priority bonuses."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from inbox_triage.classifier import Classifier
from inbox_triage.extract import (
    dated_texts,
    extract_action_items,
    extract_dates,
    extract_due_dates,
    is_forward,
    is_reply,
    unique_dates,
)
from inbox_triage.models import DateMention, Email, TriageResult
from inbox_triage.parser import ErrorHandler
from inbox_triage.rules import RuleSet, clamp_priority


def _bonus(
    ruleset: RuleSet, action_items: list[str], due_dates: list[DateMention], sent: date | None
) -> tuple[int, list[str]]:
    """Return the priority bonus for extracted details, with its reasons.

    Only due dates count for the deadline bonus: a date that is merely
    mentioned ("thanks for your help today") or quoted from an earlier message
    says nothing about urgency.
    """
    bonus = 0
    reasons: list[str] = []
    if action_items:
        points = min(len(action_items) * ruleset.action_item_bonus, ruleset.action_item_bonus_cap)
        if points:
            bonus += points
            reasons.append(f"+{points} priority: {len(action_items)} action item(s)")
    if sent is not None and ruleset.deadline_bonus:
        near = [
            d for d in due_dates if 0 <= (d.date - sent).days <= ruleset.deadline_window_days
        ]
        if near:
            bonus += ruleset.deadline_bonus
            reasons.append(
                f"+{ruleset.deadline_bonus} priority: due date within "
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
    reply = is_reply(email.subject, email.headers)
    forwarded = is_forward(email.subject, email.body, reply=reply)
    action_items = extract_action_items(
        email.body, forwarded=forwarded, reply=reply, part_lines=email.part_lines
    )
    # The subject is read on its own: "Project deadline" above "Tomorrow I am away"
    # does not make tomorrow the deadline. In a forward or a quote, "tomorrow" is the day
    # after the original message was sent, not after it was passed on or answered.
    texts, own_texts = dated_texts(
        email.subject,
        email.body,
        sent,
        forwarded=forwarded,
        reply=reply,
        part_lines=email.part_lines,
    )
    dates = unique_dates(
        mention
        for text, day, relative in texts
        for mention in extract_dates(text, day, relative=relative)
    )

    wants_details = classification.category not in ruleset.no_bonus_categories
    due_dates: list[DateMention] = []
    if wants_details:
        due_dates = unique_dates(
            mention
            for text, day, relative in own_texts
            for mention in extract_due_dates(text, day, relative=relative)
        )

    # Everything is added up first and limited to 0..100 once, at the end.
    score = classification.priority
    if classification.raw_priority is not None:
        score = classification.raw_priority
    if classification.source == "rules" and wants_details:
        bonus, reasons = _bonus(ruleset, action_items, due_dates, sent)
        score += bonus
        classification.reasons.extend(reasons)
    if found and found.override.priority:
        points = found.override.priority
        score += points
        classification.reasons.append(found.reason(f"{points:+d} priority"))
    classification.priority = clamp_priority(score)

    return TriageResult(
        email=email,
        classification=classification,
        action_items=action_items,
        dates=dates,
        due_dates=due_dates,
    )


def collapse_duplicates(emails: Iterable[Email]) -> tuple[list[Email], list[tuple[Email, Email]]]:
    """Drop repeated copies of a message, keeping the first one.

    Returns the messages to triage and ``(duplicate, kept)`` pairs. Two messages
    are the same when they share a ``Message-ID`` header, sender, subject and
    body. The content is compared as well because a ``Message-ID`` is chosen by
    the sender: a forged one must not be able to hide a different message.
    """
    kept: list[Email] = []
    duplicates: list[tuple[Email, Email]] = []
    seen: dict[tuple[str, str, str, str], Email] = {}
    for email in emails:
        message_id = email.headers.get("message-id", "").strip()
        if not message_id:
            kept.append(email)
            continue
        key = (message_id, email.sender_address, email.subject, email.body)
        if key in seen:
            duplicates.append((email, seen[key]))
        else:
            seen[key] = email
            kept.append(email)
    return kept, duplicates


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
