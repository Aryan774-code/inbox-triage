from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from inbox_triage.digest import build_digest, render_markdown
from inbox_triage.models import Email
from inbox_triage.pipeline import triage
from inbox_triage.rules import RuleClassifier, load_rules
from inbox_triage.threads import group_threads

from .conftest import make_email

RULESET = load_rules()
START = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


def mail(name: str, hour: int | None = 0, **headers: str) -> Email:
    """``mail("b", 1, in_reply_to="<a>")``: message <b>, sent an hour after START."""
    fields = {"message_id": f"<{name}>", **headers}
    return make_email(
        subject=name,
        headers={k.replace("_", "-"): v for k, v in fields.items() if v},
        date=None if hour is None else START + timedelta(hours=hour),
    )


def grouped(*emails: Email) -> list[list[str]]:
    return [[emails[i].subject for i in t.members] for t in group_threads(emails)]


def test_replies_join_their_thread_and_are_sorted_by_date() -> None:
    late = mail("c", 2, references="<a> <b>")
    assert grouped(late, mail("x"), mail("b", 1, in_reply_to="<a>"), mail("a", 0)) == [
        ["a", "b", "c"],
        ["x"],
    ]


def test_replies_to_a_message_that_is_not_present_are_grouped() -> None:
    emails = [mail("b", 1, in_reply_to="<gone>"), mail("c", 2, references="<gone> <also-gone>")]
    (thread,) = group_threads(emails)
    assert thread.id == "<gone>"
    assert thread.members == (0, 1)


def test_same_subject_without_header_link_is_not_a_thread() -> None:
    emails = [make_email(subject="Re: Hello", headers={"Message-ID": f"<{n}>"}) for n in range(2)]
    assert len(group_threads(emails)) == 2


def test_messages_without_ids_stay_separate_but_can_still_reply() -> None:
    assert grouped(
        mail("n1", message_id=""), mail("n2", message_id=""), mail("a"), mail("n3", 1, message_id="", in_reply_to="<a>")
    ) == [["n1"], ["n2"], ["a", "n3"]]


def test_reference_cycles_and_self_references_terminate() -> None:
    assert grouped(
        mail("a", 0, in_reply_to="<c>"),
        mail("b", 1, in_reply_to="<a>"),
        mail("c", 2, in_reply_to="<b>"),
        mail("d", 3, in_reply_to="<d>", references="<d> <d>"),
    ) == [["a", "b", "c"], ["d"]]


def test_duplicate_ids_keep_every_message() -> None:
    assert grouped(mail("a"), mail("a"), mail("b", 1, in_reply_to="<a>")) == [["a", "a", "b"]]


def test_undated_messages_come_last_in_their_thread() -> None:
    assert grouped(mail("b", None, in_reply_to="<a>"), mail("a")) == [["a", "b"]]


def test_free_text_and_empty_reference_headers_are_ignored() -> None:
    assert grouped(
        mail("a", in_reply_to="Your message of Monday from sam@example.com"),
        mail("b", in_reply_to="Your message of Monday from sam@example.com"),
        mail("c", in_reply_to="<>", references="<> < >"),
        mail("d", in_reply_to="<>"),
    ) == [["a"], ["b"], ["c"], ["d"]]


def test_unbracketed_ids_are_matched() -> None:
    assert grouped(mail("a", message_id="a@host"), mail("b", 1, in_reply_to="<a@host>")) == [["a", "b"]]


def test_very_long_reference_chain() -> None:
    emails = [mail(str(n), 0, in_reply_to=f"<{n - 1}>") for n in range(5000)]
    assert len(group_threads(emails)) == 1


def test_thread_is_shown_in_json_and_markdown() -> None:
    emails = [mail("reply", 1, in_reply_to="<first>"), mail("first"), mail("other")]
    results = triage(emails, RuleClassifier(RULESET), RULESET)
    digest = build_digest(results, date(2026, 12, 28), "x")

    thread, single = digest["threads"]
    assert (thread["id"], thread["subject"], thread["count"]) == ("<first>", "first", 2)
    assert thread["first_date"] == "2026-12-28T09:00:00+00:00"
    assert thread["last_date"] == "2026-12-28T10:00:00+00:00"
    assert thread["participants"] == ["sam@example.com"]
    assert [digest["messages"][i]["subject"] for i in thread["messages"]] == ["first", "reply"]
    assert single["count"] == 1
    assert {m["subject"]: m["thread_id"] for m in digest["messages"]} == {
        "first": "<first>",
        "reply": "<first>",
        "other": "<other>",
    }

    markdown = render_markdown(digest)
    assert "## Threads\n\n- first - 2 messages, highest priority 40\n  - 2026-12-28 09:00 - Sam: first" in markdown
    assert '- Thread: 2 of 2 in "first"' in markdown


def test_no_thread_section_without_a_real_thread() -> None:
    results = triage([mail("a")], RuleClassifier(RULESET), RULESET)
    assert "Thread" not in render_markdown(build_digest(results, date(2026, 12, 28), "x"))
