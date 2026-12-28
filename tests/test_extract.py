from __future__ import annotations

from datetime import date

from inbox_triage.extract import clean_body, extract_action_items, extract_dates, split_sentences

MONDAY = date(2026, 12, 28)


def test_action_items_are_request_sentences() -> None:
    body = (
        "Hi Alex,\n\n"
        "The report is attached. Could you check the totals\nand reply by Friday?\n\n"
        "Please also book the meeting room. Nothing else from my side.\n"
    )
    assert extract_action_items(body) == [
        "Could you check the totals and reply by Friday?",
        "Please also book the meeting room.",
    ]


def test_bullets_and_todo_lines() -> None:
    body = "Next steps:\n- Please update the runbook\n- Lunch was great\nTODO: rotate the API token\n"
    assert extract_action_items(body) == ["Please update the runbook", "TODO: rotate the API token"]


def test_boilerplate_is_not_an_action_item() -> None:
    body = "Please find attached the minutes.\nPlease do not reply to this email.\n"
    assert extract_action_items(body) == []


def test_quoted_reply_and_signature_are_ignored() -> None:
    body = (
        "Sounds good.\n\n"
        "On Mon, 21 Dec 2026 at 10:00, Sam <sam@example.com> wrote:\n"
        "> Please send the contract.\n"
    )
    assert extract_action_items(body) == []
    assert clean_body("Hello\n> Please quoted\n-- \nPlease call me\n") == "Hello"


def test_limit_and_deduplication() -> None:
    body = "\n\n".join(["Please do task one."] * 3 + [f"Please do item {n}." for n in range(10)])
    items = extract_action_items(body, limit=4)
    assert len(items) == 4
    assert items[0] == "Please do task one."
    assert len(set(items)) == 4


def test_split_sentences_keeps_abbreviation_free_text_intact() -> None:
    assert split_sentences("First one. Second one!\n\nThird") == ["First one.", "Second one!", "Third"]


def test_absolute_dates() -> None:
    text = "Kickoff on 2027-01-04, review 15 January 2027, launch March 3rd, 2027."
    assert [(m.text, m.date) for m in extract_dates(text, MONDAY)] == [
        ("2027-01-04", date(2027, 1, 4)),
        ("15 January 2027", date(2027, 1, 15)),
        ("March 3rd, 2027", date(2027, 3, 3)),
    ]


def test_yearless_dates_roll_forward() -> None:
    mentions = extract_dates("Due 30 Dec. Then again on Feb 2.", MONDAY)
    assert [m.date for m in mentions] == [date(2026, 12, 30), date(2027, 2, 2)]


def test_relative_dates_and_weekdays() -> None:
    mentions = extract_dates("Send it today, or tomorrow at the latest. Call on Monday.", MONDAY)
    assert [(m.text.lower(), m.date) for m in mentions] == [
        ("today", date(2026, 12, 28)),
        ("tomorrow", date(2026, 12, 29)),
        ("monday", date(2027, 1, 4)),  # strictly after the reference Monday
    ]


def test_without_reference_only_full_dates_are_returned() -> None:
    mentions = extract_dates("tomorrow, Friday, 3 March, or 2027-03-03", reference=None)
    assert [m.date for m in mentions] == [date(2027, 3, 3)]


def test_invalid_and_duplicate_dates() -> None:
    mentions = extract_dates("2027-02-30 is not real. 2027-03-01 and 1 March 2027 are equal.", MONDAY)
    assert [m.date for m in mentions] == [date(2027, 3, 1)]


def test_month_word_without_a_day_is_not_a_date() -> None:
    assert extract_dates("You may want to march on.", MONDAY) == []
