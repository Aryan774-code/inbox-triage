"""Regression tests for the fixes of 0.4.7: weekdays next to dates, signatures, quoted dates."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from inbox_triage.extract import extract_dates, extract_due_dates
from inbox_triage.models import Email, TriageResult
from inbox_triage.parser import parse_bytes
from inbox_triage.pipeline import triage_email
from inbox_triage.rules import RuleClassifier, load_rules

from .conftest import make_email

RULES = load_rules()
WEDNESDAY = date(2027, 1, 6)
SENT = datetime(2027, 1, 6, 9, 0, tzinfo=timezone.utc)


def days(text: str) -> tuple[list[str], list[str]]:
    """Return the due dates and all dates of a text written on 6 January 2027."""
    due, dates = extract_due_dates(text, WEDNESDAY), extract_dates(text, WEDNESDAY)
    return [d.date.isoformat() for d in due], [d.date.isoformat() for d in dates]


def triaged(email: Email) -> TriageResult:
    return triage_email(email, RuleClassifier(RULES), RULES)


# --- a weekday and its date -------------------------------------------------------------

FRIDAY_15 = "2027-01-15"
MONDAY_18 = "2027-01-18"


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("by Friday (15 January 2027)", FRIDAY_15),
        ("by Friday [Jan 15]", FRIDAY_15),
        ("by Friday (the 15 January)", FRIDAY_15),
        ("by Friday - 15 January", FRIDAY_15),
        ("by Friday \u2013 15 January 2027", FRIDAY_15),
        ("by Friday\u20142027-01-15", FRIDAY_15),
        ("by Friday\n(15 January)", FRIDAY_15),
        ("by Friday next week (15 January)", FRIDAY_15),
        ("by Monday morning, 18 January", MONDAY_18),
        ("by Monday evening (18 January)", MONDAY_18),
        ("by Monday at noon, January 18", MONDAY_18),
        ("by Monday 9am, 18 January", MONDAY_18),
        ("by Monday at 17.30, 18 January", MONDAY_18),
        # Short names.
        ("by Fri 15 Jan", FRIDAY_15),
        ("by Fri, Jan 15", FRIDAY_15),
        ("by Fri. 15 January 2027", FRIDAY_15),
        ("by fri (15 Jan)", FRIDAY_15),
        ("by 5pm on Mon 18 Jan", MONDAY_18),
        ("by Fri 18 Jan", MONDAY_18),  # as for "Friday 18 January"
        # A time with a dot.
        ("by 17.30 Jan 15", FRIDAY_15),
        ("by 9.15 Jan 15, 2027", FRIDAY_15),
        ("by 17.30 on 15 January", FRIDAY_15),
        ("no later than 12.00 Jan 15", FRIDAY_15),
        ("by 5.30 pm on Jan 15", FRIDAY_15),
    ],
)
def test_the_date_next_to_a_weekday_or_time_is_due(text: str, day: str) -> None:
    assert days(f"Please send it {text}.") == ([day], [day])


NEXT_FRIDAY = "2027-01-08"


@pytest.mark.parametrize(
    ("text", "due", "dates"),
    [
        # Forms that worked before, whatever day the date falls on.
        ("by Friday, 15 January 2027", [FRIDAY_15], [FRIDAY_15]),
        ("by Friday, 14 January 2027", ["2027-01-14"], ["2027-01-14"]),
        ("by 15 January (Friday)", [FRIDAY_15], [FRIDAY_15]),
        # The date is another day than the weekday, or belongs to something else.
        ("by Friday (14 January)", [NEXT_FRIDAY], [NEXT_FRIDAY, "2027-01-14"]),
        ("by Friday - 14 January", [NEXT_FRIDAY], [NEXT_FRIDAY, "2027-01-14"]),
        ("by Friday or 15 January", [NEXT_FRIDAY], [NEXT_FRIDAY, FRIDAY_15]),
        ("by Friday\n- 15 January: kickoff", [NEXT_FRIDAY], [NEXT_FRIDAY, FRIDAY_15]),
        ("by Friday\n\n(15 January)", [NEXT_FRIDAY], [NEXT_FRIDAY, FRIDAY_15]),
        ("by Friday. (15 January is a holiday)", [NEXT_FRIDAY], [NEXT_FRIDAY, FRIDAY_15]),
        ("by Friday. 15 January is a holiday", [], [FRIDAY_15]),
        # Short names are words, too.
        ("He sat in the sun, wed by Fri or Sat", [], []),
        ("before Sat, tomorrow I am away", [], ["2027-01-07"]),
        ("by Sun. 15 January is a holiday", [], [FRIDAY_15]),
        ("The sun 15 January was low", [], [FRIDAY_15]),
        # Versions, amounts, sections, and days written with a dot.
        ("by v2.5 May", [], ["2027-05-05"]),
        ("before 2.5 May", [], ["2027-05-05"]),
        ("before 3.12 on Friday", [], [NEXT_FRIDAY]),
        ("EUR 17.30 Jan 15", [], ["2027-01-30"]),
        ("amount due: 12.50 on Friday", [], [NEXT_FRIDAY]),
        ("It rose by 17.30 on Friday", [], [NEXT_FRIDAY]),
        ("It went up by 17.30 on Friday", [], [NEXT_FRIDAY]),
        ("section 4.12 March", [], ["2027-03-12"]),
        ("by 12.10 on Friday", [], [NEXT_FRIDAY]),
    ],
)
def test_other_wordings_keep_their_dates(text: str, due: list[str], dates: list[str]) -> None:
    assert days(text) == (due, dates)


def test_a_later_date_in_brackets_does_not_raise_the_priority() -> None:
    bracket, comma = (
        triaged(make_email(body=f"The report is due by Friday{text}.", date=SENT))
        for text in (" (15 January 2027)", ", 15 January 2027")
    )
    assert bracket.classification.priority == comma.classification.priority


def test_a_weekday_and_its_date_are_due_without_a_sent_date() -> None:
    for text in ("by Friday (15 January 2027)", "by Fri 15 January 2027"):
        assert [d.date for d in extract_due_dates(text)] == [date(2027, 1, 15)]


# --- a signature ends with its part ------------------------------------------------------

ASK = "Please send the form by 15 January 2027."
SIGNATURE = "-- \nDana Kim"


def parts(*texts: str, subject: str = "Report", kind: str = "plain", extra: str = "") -> TriageResult:
    """Triage a message with these text parts and a picture between them."""
    picture = "--B\nContent-Type: image/png; name=a.png\n\nxx\n"
    body = picture.join(f"--B\nContent-Type: text/{kind}\n\n{text}\n" for text in texts)
    return triaged(
        parse_bytes(
            f"From: dana@example.com\nSubject: {subject}\nDate: Wed, 06 Jan 2027 09:00:00 +0000\n"
            f"{extra}MIME-Version: 1.0\nContent-Type: multipart/mixed; boundary=B\n\n{body}--B--\n".encode(),
            "test",
        )
    )


def found(result: TriageResult) -> tuple[list[str], list[str]]:
    return result.action_items, [d.date.isoformat() for d in result.due_dates]


@pytest.mark.parametrize("subject", ["Report", "Re: Report", "Fwd: Report"])
def test_text_below_the_part_with_a_signature_is_read(subject: str) -> None:
    first = f"This is the damage.\n{SIGNATURE}"
    assert found(parts(first, ASK, subject=subject)) == ([ASK], [FRIDAY_15])
    # The second part has a signature as well, and there is a third one.
    second = f"{ASK}\n{SIGNATURE}\nPlease call by 7 January."
    assert found(parts(first, second, "We need a picture.", subject=subject)) == (
        [ASK, "We need a picture."],
        [FRIDAY_15],
    )


def test_an_html_part_with_a_signature() -> None:
    first = "<p>This is the damage.</p><div>-- <br>Dana Kim</div>"
    assert found(parts(first, f"<p>{ASK}</p>", kind="html")) == ([ASK], [FRIDAY_15])


@pytest.mark.parametrize(
    "footer",
    [
        "-- \nPlease visit our page by Friday.",
        "_____________\nUsers mailing list\nPlease write to users@example.com by Friday.",
        "You are receiving this email because you signed up.\nPlease update your settings by Friday.",
        "Example Ltd\n\nPlease consider the environment before printing this email.",
        "If you are not the intended recipient, please delete it by Friday.",
    ],
    ids=["signature", "list", "subscription", "environment", "disclaimer"],
)
@pytest.mark.parametrize("subject", ["Report", "Fwd: Report"])
def test_a_footer_below_a_signature_is_not_an_action_item(footer: str, subject: str) -> None:
    first = f"This is the damage.\n{SIGNATURE}"
    assert found(parts(first, footer, subject=subject)) == ([], [])
    assert found(parts(first, ASK, footer, subject=subject)) == ([ASK], [FRIDAY_15])
    assert found(parts(first, footer, ASK, subject=subject)) == ([ASK], [FRIDAY_15])


def test_a_request_above_a_disclaimer_is_read() -> None:
    text = f"{ASK}\n\nThis mail is only for the intended recipient."
    assert found(parts(f"Hello\n{SIGNATURE}", text)) == ([ASK], [FRIDAY_15])


@pytest.mark.parametrize(
    "heading",
    [
        "From: Bob <bob@example.com>\nSent: Monday, December 7, 2026 9:00 AM\nTo: Dana\nSubject: Report",
        "-----Original Message-----\nFrom: Bob <bob@example.com>",
        "On Mon, 7 Dec 2026 at 10:00, Bob <bob@example.com> wrote:",
    ],
    ids=["outlook", "original-message", "on-wrote"],
)
def test_a_quote_below_a_signature_goes_on_in_the_next_part(heading: str) -> None:
    first = f"Done.\n{SIGNATURE}\n\n{heading}\n\nSee the picture."
    assert found(parts(first, ASK, subject="Re: Report")) == ([], [])
    marked = f"Done.\n{SIGNATURE}\n\nOn Mon, 7 Dec 2026, Bob wrote:\n> See the picture."
    assert found(parts(marked, f"> {ASK}", subject="Re: Report")) == ([], [])


# --- relative dates in a quote -------------------------------------------------------------

QUESTION = "Can you send it tomorrow?"
OUTLOOK = "From: Ben <ben@example.com>\nSent: {}\nTo: Dana\nSubject: Report\n\n"
ON_7_DECEMBER = {
    "gmail": "On Mon, 7 Dec 2026 at 10:00, Ben <ben@example.com> wrote:\n> ",
    "gmail-us": "On Mon, Dec 7, 2026 at 10:00\u202fAM Ben Long-Name\n<ben@example.com> wrote:\n\n> ",
    "apple": "> On 7 Dec 2026, at 10:00, Ben <ben@example.com> wrote:\n> \n> ",
    "yahoo": "On Monday, December 7, 2026 at 10:00:00 AM GMT+1, Ben <ben@example.com> wrote:\n\n> ",
    "thunderbird": "On 2026-12-07 10:00, Ben wrote:\n> ",
    "german": "Am 07.12.2026 um 10:00 schrieb Ben:\n> ",
    "unmarked": "On Mon, 7 Dec 2026 at 10:00, Ben <ben@example.com> wrote:\n\n",
    "outlook": "_" * 32 + "\n" + OUTLOOK.format("Monday, December 7, 2026 10:00 AM"),
    "outlook-bare": OUTLOOK.format("07 December 2026 10:00"),
    "outlook-old": "-----Original Message-----\n" + OUTLOOK.format("Monday, 7 December 2026 10:00"),
}


def mentioned(body: str, sent: datetime | None = SENT) -> list[str]:
    result = triaged(make_email(subject="Re: Report", body=body, date=sent))
    return [d.date.isoformat() for d in result.dates]


@pytest.mark.parametrize("heading", ON_7_DECEMBER.values(), ids=ON_7_DECEMBER)
def test_tomorrow_in_a_quote_counts_from_the_quoted_message(heading: str) -> None:
    for own in ("Yes, done.", f"Yes, done.\n{SIGNATURE}"):
        dates = mentioned(f"{own}\n\n{heading}{QUESTION}")
        # "07.12.2026" says when the quote was written, but is not listed itself.
        assert [day for day in dates if day != "2026-12-07"] == ["2026-12-08"]


@pytest.mark.parametrize(
    "heading",
    [
        "On 12/7/26 10:00 AM, Ben wrote:\n> ",
        "Ben wrote:\n> ",
        "> ",
        "From: Ben\nSent: 07/12/2026 10:00\nSubject: Report\n\n",
        "-----Original Message-----\n",
    ],
    ids=["slashes", "no-date", "only-marks", "outlook-slashes", "original-message"],
)
def test_tomorrow_is_left_out_when_the_quoted_day_is_unknown(heading: str) -> None:
    assert mentioned(f"Yes, done.\n\n{heading}{QUESTION}") == []
    # Dates that say the day are still found.
    assert mentioned(f"Yes, done.\n\n{heading}By 15 January 2027.") == [FRIDAY_15]


def test_each_nested_quote_counts_from_its_own_day() -> None:
    marked = (
        "Yes.\n\nOn Mon, 7 Dec 2026 at 10:00, Ben <ben@example.com> wrote:\n> See you tomorrow.\n>\n"
        "> On Tue, 1 Dec 2026 at 10:00, Cy <cy@example.com> wrote:\n>> On Friday?\n> Not today."
    )
    assert mentioned(marked) == [
        "2026-12-07", "2026-12-08", "2026-12-01", "2026-12-04",
    ]  # fmt: skip
    unmarked = (
        f"Yes.\n\n{OUTLOOK.format('Monday, 7 December 2026 10:00')}See you tomorrow.\n\n"
        f"{OUTLOOK.format('Tuesday, 1 December 2026 10:00')}On Friday?"
    )
    assert mentioned(unmarked) == ["2026-12-07", "2026-12-08", "2026-12-01", "2026-12-04"]


def test_answers_between_the_lines_of_a_quote() -> None:
    body = (
        "On Mon, 7 Dec 2026 at 10:00, Ben <ben@example.com> wrote:\n> Today?\nNo, tomorrow.\n\n"
        "> And on Friday?\nOn Monday."
    )
    assert mentioned(body) == ["2026-12-07", "2027-01-07", "2026-12-11", "2027-01-11"]


def test_the_words_of_the_sender_count_from_the_reply() -> None:
    quote = f"\n\n{ON_7_DECEMBER['gmail']}{QUESTION}"
    result = triaged(make_email(subject="Re: Report", body=f"Please sign by tomorrow.{quote}", date=SENT))
    assert found(result) == (["Please sign by tomorrow."], ["2027-01-07"])
    assert "2027-01-07" in [d.date.isoformat() for d in result.dates]
    # A line that an mbox file marked is no quote, and neither is a form.
    assert mentioned(">From tomorrow on I am away.") == ["2027-01-07"]
    form = make_email(subject="Enquiry", body=f"{OUTLOOK.format('7 December 2026')}Call me tomorrow.", date=SENT)
    assert [d.date.isoformat() for d in triaged(form).dates] == ["2026-12-07", "2027-01-07"]


def test_a_reply_without_a_date_header() -> None:
    body = f"By tomorrow.\n\n{ON_7_DECEMBER['gmail']}{QUESTION}"
    assert mentioned(body, sent=None) == ["2026-12-07", "2026-12-08"]


def test_a_reply_with_many_headings_and_parts_is_read() -> None:
    body = "Hi\n" + "On Mon, 7 Dec 2026, Bob wrote:\nFrom: a\n" * 5000
    assert mentioned(body) == ["2026-12-07"]
    assert found(parts(*[SIGNATURE] * 500, ASK)) == ([ASK], [FRIDAY_15])
