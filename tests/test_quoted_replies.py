"""A reply is filed by what its sender wrote, in the reply styles of common mail programs."""

from __future__ import annotations

from datetime import date

import pytest

from inbox_triage.extract import clean_body, extract_action_items, is_forward, strip_quoted
from inbox_triage.parser import html_to_text, parse_bytes
from inbox_triage.pipeline import triage_email
from inbox_triage.rules import RuleClassifier, load_rules

OWN = "Thanks, all fine now."
OLD = "URGENT: outage. Please confirm immediately, by 1 January 2027."

OUTLOOK = f"""{OWN}

From: Bob <bob@example.com>
Sent: Wednesday, 30 December 2026 09:00
To: Ann <ann@example.com>
Cc: Carl <carl@example.com>
Subject: status

{OLD}"""

OUTLOOK_HTML = f"""<p>{OWN}</p>
<div style="border-top:solid #E1E1E1 1.0pt"><p><b>From:</b> Bob &lt;bob@example.com&gt;<br>
<b>Sent:</b> Wednesday, 30 December 2026 09:00<br><b>To:</b> Ann<br><b>Subject:</b> status</p></div>
<p>{OLD}</p>"""

CITE_HTML = f'<p>{OWN}</p><blockquote type="cite"><p>{OLD}</p></blockquote>'
GMAIL_HTML = f'<div>{OWN}</div><blockquote class="x gmail_quote"><p>{OLD}</p></blockquote>'


def message(body: str, *, subject: str = "Re: status", html: bool = False) -> bytes:
    kind = "html" if html else "plain"
    return (
        f"From: ann@example.com\nSubject: {subject}\nDate: Thu, 31 Dec 2026 10:00:00 +0000\n"
        f"MIME-Version: 1.0\nContent-Type: text/{kind}; charset=utf-8\n"
        f"Content-Transfer-Encoding: 8bit\n\n{body}"
    ).encode()


def triaged(body: str, **kwargs: object):
    rules = load_rules()
    return triage_email(parse_bytes(message(body, **kwargs), "x"), RuleClassifier(rules), rules)


@pytest.mark.parametrize(
    ("body", "html"),
    [(OUTLOOK, False), (OUTLOOK_HTML, True), (CITE_HTML, True), (GMAIL_HTML, True)],
    ids=["outlook", "outlook-html", "cite", "gmail"],
)
def test_a_reply_is_not_filed_by_the_message_it_quotes(body: str, html: bool) -> None:
    alone = triaged(f"<p>{OWN}</p>" if html else OWN, html=html)
    result = triaged(body, html=html)
    assert result.classification.category == alone.classification.category == "personal"
    assert result.classification.priority == alone.classification.priority
    assert result.action_items == []
    assert result.due_dates == []


@pytest.mark.parametrize(
    "header",
    [
        "Von: Bob <bob@example.com>\nGesendet: Mittwoch, 30. Dezember 2026 09:00\nAn: Ann\nBetreff: x",
        "De : Bob <bob@example.com>\nEnvoyé : mercredi 30 décembre 2026 09:00\nÀ : Ann\nObjet : x",
        "De: Bob <bob@example.com>\nEnviado: miércoles, 30 de diciembre de 2026\nPara: Ann\nAsunto: x",
        "*From:* Bob <bob@example.com>\n*Sent:* Wednesday\n*To:* Ann\n*Subject:* x",
        "From: Bob <bob@example.com>\n\nDate: Wednesday\n\nSubject: x\n\nTo: Ann",
        "Am Mi., 30. Dez. 2026 um 09:00 Uhr schrieb Bob <bob@example.com>:",
        "Le mer. 30 déc. 2026 à 09:00, Bob <bob@example.com> a écrit\u00a0:",
        "El mié, 30 dic 2026 a las 9:00, Bob (<bob@example.com>) escribió:",
    ],
)
def test_the_start_of_an_unmarked_quote_is_recognised(header: str) -> None:
    assert strip_quoted(f"{OWN}\n\n{header}\n\n{OLD}") == OWN


@pytest.mark.parametrize(
    "body",
    [
        "Trip details\nFrom: Paris\nDate: 5 January\nTo: Rome\nPlease book it.",
        "From: now on, please send it to me.",
        "Le patron a écrit :\nPlease reply.",
        "Notes\nFrom: Bob\n\nPlease read.\n\nSubject: none",
    ],
)
def test_text_that_only_looks_like_a_header_is_kept(body: str) -> None:
    assert strip_quoted(body) == body


def test_a_header_block_with_nothing_above_it_is_the_message() -> None:
    body = OUTLOOK.partition("\n\n")[2]
    assert OLD in strip_quoted(body)


def test_text_below_a_marked_html_quote_is_still_the_senders() -> None:
    text = html_to_text(f'<blockquote type="cite">{OLD}</blockquote><p>Please call me.</p>')
    assert clean_body(text) == "Please call me."


def test_only_quotes_marked_by_a_mail_program_are_left_out() -> None:
    assert html_to_text("<p>See</p><blockquote><p>Please pay.</p></blockquote>") == (
        "See\n\nPlease pay."
    )


def test_nested_and_unclosed_quotes() -> None:
    nested = (
        '<p>A</p><blockquote type="cite">b<blockquote>c</blockquote>d</blockquote>'
        '<p>E</p></blockquote><blockquote type="cite">f'
    )
    assert clean_body(html_to_text(nested)).split() == ["A", "E"]


def test_a_message_that_is_one_big_quote_is_read() -> None:
    """Otherwise spam could hide from the rules inside a quote."""
    spam = '<blockquote type="cite">You have won the lottery! Act now.</blockquote>'
    assert triaged(spam, html=True).classification.category == "spam-like"


@pytest.mark.parametrize("subject", ["Fwd: status", "FW: status", "WG: status", "TR : status", "RV: x"])
@pytest.mark.parametrize(("body", "html"), [(OUTLOOK, False), (OUTLOOK_HTML, True), (CITE_HTML, True)])
def test_a_forward_is_read_whole(subject: str, body: str, html: bool) -> None:
    assert is_forward(subject)
    result = triaged(body, subject=subject, html=html)
    assert result.classification.category == "urgent"
    assert any("Please confirm" in item for item in result.action_items)
    assert [due.date for due in result.due_dates] == [date(2027, 1, 1)]


def test_action_items_of_a_reply_leave_the_quote_out() -> None:
    assert extract_action_items(OUTLOOK) == []
    assert extract_action_items(OUTLOOK, forwarded=True) != []
