"""Relative dates in a forward count from the day the original message was sent."""

from __future__ import annotations

from datetime import date

import pytest

from inbox_triage import extract
from inbox_triage.extract import extract_dates, extract_due_dates
from inbox_triage.pipeline import triage_email
from inbox_triage.rules import RuleClassifier, load_rules

from .conftest import make_email

RULES = load_rules()
ASK = "Please send the form by tomorrow. The room is booked until Friday."
# The original is from Monday 7 December; it is passed on on Monday 28 December.
GMAIL = "---------- Forwarded message ---------\nFrom: Bob <bob@example.com>\nDate: {}\nSubject: form\nTo: <dana@example.com>\n\n"
OUTLOOK = "From: Bob <bob@example.com>\nSent: {}\nTo: Dana\nSubject: form\n\n"


def triaged(body: str, subject: str = "Fwd: form", **headers: str):
    return triage_email(
        make_email(subject=subject, body=body, headers=headers), RuleClassifier(RULES), RULES
    )


def found(body: str, subject: str = "Fwd: form", **headers: str) -> tuple[list[str], list[str]]:
    """Return the due dates and all dates of a message sent on 28 December 2026."""
    result = triaged(body, subject, **headers)
    return (
        [mention.date.isoformat() for mention in result.due_dates],
        [mention.date.isoformat() for mention in result.dates],
    )


def quoted(text: str) -> str:
    return "".join(f"> {line}".rstrip() + "\n" for line in text.splitlines())


ON_7_DECEMBER = {
    "gmail": GMAIL.format("Mon, 7 Dec 2026 at 09:00"),
    "gmail-us": GMAIL.format("Mon, Dec 7, 2026 at 9:00\u202fAM"),
    "gmail-html": GMAIL.format("Mon, 7 Dec 2026 at 09:00").replace("\n", "\n\n"),
    "thunderbird": "-------- Forwarded Message --------\nSubject: form\nDate: Mon, 7 Dec 2026 09:00:00 +0000\n"
    "From: Bob <bob@example.com>\nTo: dana@example.com\n\n",
    "outlook": OUTLOOK.format("Monday, December 7, 2026 9:00 AM"),
    "outlook-uk": "_" * 32 + "\n" + OUTLOOK.format("07 December 2026 09:00"),
    "original-message": "-----Original Message-----\n" + OUTLOOK.format("Monday, 7 December 2026 09:00"),
    "yahoo": "   ----- Forwarded message ----- From: Bob <bob@example.com>To: Dana <dana@example.com>"
    "Sent: Monday, December 7, 2026 at 09:00:00 AM GMTSubject: form\n ",
    "apple": "Begin forwarded message:\n\n> From: Bob <bob@example.com>\n> Subject: form\n"
    "> Date: 7 December 2026 at 09:00:00 GMT\n> To: dana@example.com\n>\n> ",
    "reply-line": "On Mon, Dec 7, 2026 at 9:00 AM Bob Long-Name\n<bob@example.com> wrote:\n\n> ",
    "iso": GMAIL.format("2026-12-07 09:00"),
    "dots": "-------- Weitergeleitete Nachricht --------\nVon: Bob\nDatum: 07.12.2026 09:00\nBetreff: form\n\n",
    "dots-reply-line": "Am 07.12.26 um 09:00 schrieb Bob:\n> ",
}


NOTES = {"bare": "", "note": "FYI\n\n", "signature": "FYI\n-- \nDana\n\n"}


@pytest.mark.parametrize(
    ("heading", "note"),
    [
        pytest.param(heading, note, id=f"{name}-{kind}")
        for name, heading in ON_7_DECEMBER.items()
        for kind, note in NOTES.items()
        # The one-line heading of Yahoo Mail does not end a signature above it.
        if (name, kind) != ("yahoo", "signature")
    ],
)
def test_relative_dates_count_from_the_original_message(heading: str, note: str) -> None:
    due, dates = found(note + heading + ASK)
    assert due == ["2026-12-08"]
    assert [day for day in dates if day != "2026-12-07"] == ["2026-12-08", "2026-12-11"]


@pytest.mark.parametrize(
    "heading",
    [
        GMAIL.format("07/12/2026 09:00"),  # 7 December or 12 July
        GMAIL.format("7 Dec"),
        GMAIL.format("lundi 7 décembre 2026"),
        "---------- Forwarded message ---------\nFrom: Bob\n\n",
        "On page 4 the author wrote:\n> ",
        "> ",
    ],
    ids=["slashes", "no-year", "french", "no-date", "undated-line", "only-marks"],
)
def test_relative_dates_are_left_out_when_the_original_day_is_unknown(heading: str) -> None:
    due, dates = found(f"FYI\n\n{heading}{ASK}")
    assert due == []
    assert not {"2026-12-29", "2027-01-01"} & set(dates)


def test_full_dates_and_days_without_a_year_are_always_read() -> None:
    text = "Send it by 9 January 2027, pay by 12 January."
    for day in ("Mon, 7 Dec 2026", "07/12/2026"):
        assert found(GMAIL.format(day) + text)[0] == ["2027-01-09", "2027-01-12"]
    # 12 January after the original, not after the forward a year later.
    assert found(GMAIL.format("Mon, 8 Dec 2025") + text)[0] == ["2027-01-09", "2026-01-12"]


@pytest.mark.parametrize("name", ["gmail", "outlook", "apple", "reply-line"])
def test_the_note_of_the_sender_counts_from_the_forward(name: str) -> None:
    assert found(f"Please do it by Wednesday.\n\n{ON_7_DECEMBER[name]}{ASK}")[0] == [
        "2026-12-30",
        "2026-12-08",
    ]


def test_a_note_below_a_marked_forward_counts_from_the_forward() -> None:
    body = f"FYI\n\n{ON_7_DECEMBER['apple']}{ASK}\n\nPlease do it by Wednesday."
    assert found(body)[0] == ["2026-12-08", "2026-12-30"]


def test_each_message_of_a_forwarded_conversation_has_its_own_day() -> None:
    older = "On Tue, 1 Dec 2026 at 09:00, Ann <ann@example.com> wrote:\n" + quoted(
        "Reply by Thursday.\n\nOn Mon, 23 Nov 2026 at 09:00, Al <al@example.com> wrote:\n"
        + quoted("Reply by Friday.")
    )
    body = GMAIL.format("Mon, 7 Dec 2026 at 09:00") + f"Reply by Wednesday.\n\n{older}\nReply by Friday."
    assert found(body)[0] == ["2026-12-09", "2026-12-03", "2026-11-27", "2026-12-11"]
    unmarked = OUTLOOK.format("Monday, 7 December 2026") + "Reply by Wednesday.\n\n"
    unmarked += OUTLOOK.format("Tuesday, 1 December 2026") + "Reply by Thursday."
    assert found(unmarked)[0] == ["2026-12-09", "2026-12-03"]


def test_a_forward_on_the_same_day_keeps_its_bonus() -> None:
    today = triaged(GMAIL.format("Mon, 28 Dec 2026 at 08:00") + ASK)
    old = triaged(GMAIL.format("Mon, 7 Dec 2026 at 08:00") + ASK)
    assert [d.date for d in today.due_dates] == [date(2026, 12, 29)]
    assert today.classification.priority == old.classification.priority + RULES.deadline_bonus


def test_an_attached_forward_is_a_note_of_the_sender() -> None:
    assert found("Please read the attached mail by tomorrow.")[0] == ["2026-12-29"]


@pytest.mark.parametrize(
    ("subject", "day", "due"),
    [
        ("Report due Friday", "", ["2027-01-01"]),
        ("[team] Report due Friday", "", ["2027-01-01"]),
        # The subject of a reply is as old as the conversation.
        ("Re: Report due Friday", "", []),
        ("[EXT] AW: Report due tomorrow", "", []),
        ("Re: Report due 15 January 2027", "", ["2027-01-15"]),
        ("Re: Report due 15 January", "", ["2027-01-15"]),
        # That of a forward was written with the original message.
        ("Fwd: Report due Friday", "Mon, 7 Dec 2026", ["2026-12-11"]),
        ("Fwd: Report due Friday", "07/12/2026", []),
        ("Fwd: Report due Friday", "", []),
        ("Fwd: Re: Report due Friday", "Mon, 7 Dec 2026", []),
        ("FW: [EXT] FW: Report due Friday", "Mon, 7 Dec 2026", []),
        # An edited one was written by the sender.
        ("Report due Friday", "Mon, 7 Dec 2026", ["2027-01-01"]),
    ],
)
def test_relative_dates_in_a_subject(subject: str, day: str, due: list[str]) -> None:
    body = (GMAIL.format(day) if day else "") + "Thanks."
    found_due, dates = found(body, subject)
    assert found_due == due
    assert set(due) <= set(dates) <= {*due, "2026-12-07"}


def test_a_reply_still_reads_the_words_of_its_sender() -> None:
    body = "Please send it by tomorrow.\n\nOn Mon, 7 Dec 2026, Bob <b@example.com> wrote:\n> By Friday."
    assert found(body, "Re: form")[0] == ["2026-12-29"]


def test_a_forward_without_a_date_header_can_still_have_due_dates() -> None:
    texts = extract.dated_texts(
        "Fwd: form", GMAIL.format("Mon, 7 Dec 2026") + ASK, None, forwarded=True, reply=False
    )[1]
    found_dates = [d.date for t, day, rel in texts for d in extract_due_dates(t, day, relative=rel)]
    assert found_dates == [date(2026, 12, 8)]


def test_relative_words_can_be_left_out() -> None:
    day = date(2026, 12, 28)
    text = "by tomorrow, by Friday, by 5 January"
    assert [d.date for d in extract_dates(text, day, relative=False)] == [date(2027, 1, 5)]
    assert [d.date for d in extract_due_dates(text, day, relative=False)] == [date(2027, 1, 5)]


def test_many_headings_are_read_in_reasonable_time() -> None:
    body = "On Mon, 7 Dec 2026, Bob wrote:\nFrom: a\n" * 5000
    texts, _ = extract.dated_texts("Fwd: x", body, None, forwarded=True, reply=False)
    assert len(texts) == 2
