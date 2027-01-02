from __future__ import annotations

from datetime import date

import pytest

from inbox_triage.digest import build_digest, render_markdown
from inbox_triage.extract import extract_dates, extract_due_dates
from inbox_triage.pipeline import triage
from inbox_triage.rules import RuleClassifier, load_rules

from .conftest import make_email

MONDAY = date(2026, 12, 28)
RULESET = load_rules()


@pytest.mark.parametrize(
    "text",
    [
        "Reply by Wednesday.",
        "Reply by 10:00 on Wednesday.",
        "Reply by end of day Wednesday",
        "Reply before the 30 December 2026",
        "Due date: 2026-12-30",
        "It is due on Wednesday, 30 December",
        "The deadline is 30 Dec.",
        "Your certificate expires on 2026-12-30T12:00:00Z",
        "no later than Dec 30",
    ],
)
def test_deadline_wording(text: str) -> None:
    assert [m.date for m in extract_due_dates(text, MONDAY)] == [date(2026, 12, 30)]


@pytest.mark.parametrize(
    "text",
    [
        "The meeting is on Wednesday.",
        "We met on 30 December.",
        "Delayed due to Wednesday's outage.",
        "It was written by Sam on Wednesday.",
        "By the way, Wednesday works.",
    ],
)
def test_other_dates_are_not_due_dates(text: str) -> None:
    assert extract_due_dates(text, MONDAY) == []


def due_digest(generated_on: date, **kwargs: str) -> dict:
    results = triage([make_email(**kwargs)], RuleClassifier(RULESET), RULESET)  # type: ignore[arg-type]
    return build_digest(results, generated_on, "x")


@pytest.mark.parametrize(
    ("generated_on", "status", "days", "label"),
    [
        (date(2027, 1, 2), "overdue", -3, "overdue by 3 day(s)"),
        (date(2026, 12, 30), "today", 0, "due today"),
        (date(2026, 12, 28), "upcoming", 2, "due in 2 day(s)"),
    ],
)
def test_status_is_relative_to_the_digest_date(
    generated_on: date, status: str, days: int, label: str
) -> None:
    digest = due_digest(generated_on, subject="Form", body="Send it by Wednesday.")
    (message,) = digest["messages"]
    assert message["due"] == [
        {"text": "Wednesday", "date": "2026-12-30", "status": status, "days": days}
    ]
    assert message["dates"] == [{"text": "Wednesday", "date": "2026-12-30"}]
    markdown = render_markdown(digest)
    assert f"## Due dates\n\n- 2026-12-30 ({label}): Form _(Sam)_\n" in markdown
    assert f"- Due: 2026-12-30 ({label})\n" in markdown


def test_quoted_replies_and_bulk_mail_have_no_due_dates() -> None:
    quoted = due_digest(MONDAY, body="Done!\n\n> Send it by Wednesday.\n")
    assert quoted["messages"][0]["due"] == []
    newsletter = due_digest(MONDAY, subject="Newsletter", body="Order by Wednesday. Unsubscribe")
    assert newsletter["messages"][0]["due"] == []


@pytest.mark.parametrize(
    ("subject", "body", "due", "dates"),
    [
        ("Project deadline", "Tomorrow I am away.", [], ["2026-12-29"]),
        ("Report due", "Friday was a good day.", [], ["2027-01-01"]),
        ("Plans for May", "12 people are coming.", [], []),
        ("Report due Friday", "Tomorrow I am away.", ["2027-01-01"], ["2027-01-01", "2026-12-29"]),
        ("Report due 1 January", "It is due on 1 January 2027.", ["2027-01-01"], ["2027-01-01"]),
    ],
)
def test_a_date_does_not_run_from_the_subject_into_the_body(
    subject: str, body: str, due: list[str], dates: list[str]
) -> None:
    (result,) = triage([make_email(subject=subject, body=body)], RuleClassifier(RULESET), RULESET)
    assert [d.date.isoformat() for d in result.due_dates] == due
    assert [d.date.isoformat() for d in result.dates] == dates


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("by 17:30 Dec 28", ["2026-12-28"]),
        ("by 09:15 January 4, 2027", ["2027-01-04"]),
        ("by 10:15:05 Dec 28", ["2026-12-28"]),
        ("due January 17:30", []),
        # These were right before and stay so.
        ("by 17:30 on Dec 28", ["2026-12-28"]),
        ("by 17:30 28 December", ["2026-12-28"]),
        ("by 28 December 17:30", ["2026-12-28"]),
        ("by Dec 28: 17 pages", ["2026-12-28"]),
        ("deadline:5 January", ["2027-01-05"]),
    ],
)
def test_a_time_is_not_read_as_a_day(text: str, found: list[str]) -> None:
    due = extract_due_dates(text, date(2026, 12, 21))
    assert [mention.date.isoformat() for mention in due] == found


def test_a_time_after_a_month_is_not_a_mentioned_day() -> None:
    assert extract_dates("We open on the 4th of January 17:30.", date(2026, 12, 21)) == []
