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


def message(body: str, *, subject: str = "Re: status", html: bool = False, headers: str = "") -> bytes:
    kind = "html" if html else "plain"
    return (
        f"From: ann@example.com\nSubject: {subject}\nDate: Thu, 31 Dec 2026 10:00:00 +0000\n{headers}"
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


def test_a_quote_is_found_when_the_html_source_wraps_its_header() -> None:
    """A line break in the source, here inside the "Sent:" line, is not one in the text."""
    wrapped = OUTLOOK_HTML.replace("2026 09:00", "2026\n09:00")
    assert wrapped != OUTLOOK_HTML
    result = triaged(wrapped, html=True)
    assert (result.classification.category, result.action_items) == ("personal", [])


ENQUIRY = """You have a new enquiry from your website.

From: Jane Doe <jane@example.org>
Date: 30 December 2026
Subject: Quote for 200 chairs
Message:
Could you send me a quote by 1 January 2027? It is urgent."""


def test_a_form_with_header_like_lines_is_read_whole() -> None:
    result = triaged(ENQUIRY, subject="New enquiry")
    assert result.classification.category == "urgent"
    assert result.action_items and [due.date for due in result.due_dates] == [date(2027, 1, 1)]


@pytest.mark.parametrize(
    ("subject", "headers"),
    [
        ("New enquiry", "In-Reply-To: <1@example.com>\n"),
        ("New enquiry", "References: <1@example.com>\n"),
        ("Re: New enquiry", ""),
        ("AW: New enquiry", ""),
        ("[EXTERNAL] RE: New enquiry", ""),
        ("RES: New enquiry", ""),
        ("R: New enquiry", ""),
        ("Antw: New enquiry", ""),
    ],
)
def test_the_same_lines_start_a_quote_in_a_reply(subject: str, headers: str) -> None:
    result = triaged(ENQUIRY, subject=subject, headers=headers)
    assert (result.classification.category, result.action_items, result.due_dates) == ("personal", [], [])


def test_words_that_only_start_like_a_reply_prefix() -> None:
    from inbox_triage.extract import is_reply

    assert is_reply("Re[2]: budget", {})
    for subject in ("Resources: budget", "Budget Re: Q1", "Reminder", "Request: desk"):
        assert not is_reply(subject, {})


FORWARDED = """From: Bob <bob@example.com>
Date: Wed, 30 Dec 2026 at 09:00
Subject: contract
To: Ann <ann@example.com>

Please sign the contract by 1 January 2027."""


@pytest.mark.parametrize(
    "marker",
    [
        "---------- Forwarded message ---------",
        "-------- Forwarded Message --------",
        "Begin forwarded message:",
        "-------- Weitergeleitete Nachricht --------",
        "Anfang der weitergeleiteten Nachricht:",
        "---------- Message transféré ---------",
        "Début du message transféré :",
        "---------- Mensaje reenviado ---------",
        "---------- Mensagem encaminhada ---------",
        "Inizio messaggio inoltrato:",
        "---------- Doorgestuurd bericht ---------",
    ],
)
@pytest.mark.parametrize("subject", ["For you", "Re: contract"])
def test_a_forward_is_known_by_its_marker_when_the_subject_was_edited(marker: str, subject: str) -> None:
    result = triaged(f"Hi, for you.\n\n{marker}\n{FORWARDED}", subject=subject)
    assert result.action_items == ["Please sign the contract by 1 January 2027."]
    assert [due.date for due in result.due_dates] == [date(2027, 1, 1)]
    assert result.classification.category == "action-needed"


@pytest.mark.parametrize(
    "quote",
    [
        "On Wed, 30 Dec 2026 at 10:00, Bob <bob@example.com> wrote:\n> ---------- Forwarded message ---------\n> "
        + FORWARDED.replace("\n", "\n> "),
        "From: Bob <bob@example.com>\nSent: Wednesday\nTo: Ann\nSubject: FW: contract\n\n"
        f"---------- Forwarded message ---------\n{FORWARDED}",
    ],
    ids=["marked", "outlook"],
)
def test_a_reply_to_a_forward_is_still_a_reply(quote: str) -> None:
    body = f"{OWN}\n\n{quote}"
    assert not is_forward("Re: contract", body)
    assert triaged(body, subject="Re: contract").action_items == []


@pytest.mark.parametrize(
    "start",
    [
        f"-------- Forwarded Message --------\n{FORWARDED}",
        f"-----Original Message-----\n{FORWARDED}",
        FORWARDED,
        "On Wed, 30 Dec 2026 at 10:00, Bob <bob@example.com> wrote:\n\nPlease sign the contract by 1 January 2027.",
        "> Please sign the contract by 1 January 2027.",
    ],
    ids=["marker", "original", "header", "wrote", "marks"],
)
def test_a_signature_above_the_forwarded_message_does_not_hide_it(start: str) -> None:
    body = f"Hi, for you.\n\n-- \nAnn Lee\nPlease think before you print\n\n{start}\n\n-- \nBob\nPlease visit us"
    result = triaged(body, subject="Fwd: contract")
    assert result.action_items == ["Please sign the contract by 1 January 2027."]
    assert [due.date for due in result.due_dates] == [date(2027, 1, 1)]


def test_a_forward_without_an_earlier_message_ends_at_its_signature() -> None:
    assert clean_body("See the file.\n-- \nAnn\nPlease call me", forwarded=True) == "See the file."


def test_rules_read_a_phrase_over_a_wrapped_line_of_a_marked_forward() -> None:
    result = triaged("FYI\n\n> we need it as soon as\n> possible", subject="Fwd: server")
    assert "urgent-body (+2 urgent)" in result.classification.reasons


REFERENCES = "In-Reply-To: <1@example.com>\nReferences: <1@example.com>\n"


@pytest.mark.parametrize(
    "subject", ["[EXTERNAL] FW: status", "[EXT] Fwd: status", "[EXT] [team] fw: x", "[a][b] WG: x", "FW: x"]
)
def test_a_forward_behind_a_tag_is_a_forward(subject: str) -> None:
    """Outlook gives a forward the same headers as a reply, so only the subject tells."""
    result = triaged(OUTLOOK, subject=subject, headers=REFERENCES)
    assert result.classification.category == "urgent"
    assert [due.date for due in result.due_dates] == [date(2027, 1, 1)]


@pytest.mark.parametrize(
    "subject",
    ["[EXT] Re: Fwd: status", "[EXT] Re: FW: status", "Re: [EXT] Fwd: status", "[FW: old] status", "[EXT] status"],
)
def test_a_tagged_reply_to_a_forward_is_a_reply(subject: str) -> None:
    result = triaged(OUTLOOK, subject=subject, headers=REFERENCES)
    assert (result.classification.category, result.action_items) == ("personal", [])


def quoted(text: str, mark: str = "> ") -> str:
    return "".join(f"{mark}{line}".rstrip() + "\n" for line in text.splitlines())


APPLE_HTML = (
    '<div>FYI</div><br><blockquote type="cite"><div>Begin forwarded message:</div><br>'
    "<div><b>From: </b>Bob</div><div><b>Subject: </b>contract</div><div><b>Date: </b>30 December 2026</div>"
    "<br><div>Please sign the contract by 1 January 2027.</div></blockquote>"
)


@pytest.mark.parametrize(
    ("body", "html"),
    [
        (f"FYI\n\n{quoted('Begin forwarded message:' + chr(10) * 2 + FORWARDED)}", False),
        (f"FYI, see below:\n{quoted('---------- Forwarded message ---------' + chr(10) + FORWARDED)}", False),
        (quoted(f"Begin forwarded message:\n\n{FORWARDED}"), False),
        (APPLE_HTML, True),
    ],
    ids=["apple", "dashes", "nothing-above", "apple-html"],
)
def test_a_forward_that_is_marked_as_a_quote_is_read(body: str, html: bool) -> None:
    result = triaged(body, subject="For you", html=html)
    assert result.action_items == ["Please sign the contract by 1 January 2027."]
    assert [due.date for due in result.due_dates] == [date(2027, 1, 1)]


@pytest.mark.parametrize(
    ("body", "subject"),
    [
        (f"{OWN}\n\n{quoted('Begin forwarded message:' + chr(10) + FORWARDED)}", "Re: contract"),
        # No header and no "Re:", but the line above the quote says that it is a reply.
        (f"{OWN}\n\nOn Wed, 30 Dec 2026, Bob wrote:\n{quoted('Begin forwarded message:' + chr(10) + FORWARDED)}", "x"),
        (
            f"{OWN}\n\nOn Wed, 30 Dec 2026 at 10:00, Bob <bob@example.com>\nwrote:\n\n"
            + quoted(f"Begin forwarded message:\n{FORWARDED}"),
            "x",
        ),
        (f"{OWN}\n\n{quoted('FYI' + chr(10) * 2 + 'Begin forwarded message:' + chr(10) + FORWARDED)}", "x"),
        (f"{OWN}\n\n{quoted('He began to forward the message:' + chr(10) + FORWARDED)}", "x"),
    ],
    ids=["subject", "wrote", "wrapped-wrote", "not-first", "no-marker"],
)
def test_a_quoted_forward_in_a_reply_stays_a_quote(body: str, subject: str) -> None:
    result = triaged(body, subject=subject)
    assert (result.action_items, result.due_dates) == ([], [])


SIGNED = "Lunch is at noon.\n\n-- \nBob\nPlease think before you print"


@pytest.mark.parametrize(
    "body",
    [
        quoted(SIGNED),
        quoted(SIGNED, "> > "),
        quoted(SIGNED, ">> "),
        quoted(SIGNED).replace(">\n", "\n"),  # as the text of an HTML quote looks
        quoted(SIGNED) + "\nSee you there",
    ],
    ids=["marks", "nested", "nested-tight", "blank-lines", "text-below"],
)
def test_a_signature_in_a_quoted_forward_is_left_out(body: str) -> None:
    result = triaged(f"FYI\n\n{body}", subject="Fwd: lunch")
    assert result.action_items == []
    assert clean_body(body, forwarded=True).endswith("there") == body.endswith("there")


@pytest.mark.parametrize(
    "older", [quoted("Please sign it.", "> > "), "> From: Al\n> Date: Monday\n> Subject: it\n>\n> Please sign it.\n"]
)
def test_an_older_message_below_a_quoted_signature_is_read(older: str) -> None:
    body = quoted(SIGNED) + ">\n" + older
    assert triaged(body, subject="Fwd: lunch").action_items[-1].endswith("Please sign it.")


# --- "On ... wrote:" that is indented or wrapped ----------------------------------------

SENT = "On Wednesday, December 30, 2026 at 09:00:00 AM GMT, Bob Long-Name <bob@example.com> wrote:"


@pytest.mark.parametrize(
    "heading",
    [
        SENT,
        f"    {SENT}",
        f"\t{SENT}  ",
        f"\u00a0{SENT}",
        SENT.replace(" <bob", "\n<bob"),
        SENT.replace(" <bob", "\n <bob").replace(" wrote", "\n wrote"),
        SENT.replace(" wrote", "\nwrote"),
        "On 30 Dec Bob wrote:",
        "  Am 30.12.2026 um 09:00 schrieb Bob\n<bob@example.com>:",
    ],
    ids=[
        "control",
        "indented",
        "tab",
        "no-break",
        "two-lines",
        "three-lines",
        "last-word",
        "short",
        "german",
    ],
)
@pytest.mark.parametrize("marks", ["", "> "])
def test_a_reply_heading_can_be_indented_or_wrapped(heading: str, marks: str) -> None:
    body = f"{OWN}\n\n{heading}\n\n{quoted(OLD, marks) if marks else OLD}\n"
    result = triaged(body)
    assert result.classification.category == "personal"
    assert (result.action_items, result.due_dates) == ([], [])
    assert clean_body(body) == OWN


@pytest.mark.parametrize(
    "start",
    [
        "On Monday we meet at 10:00 in the office.",
        "On Monday 4 January 2027 we open again.",
        "On Monday, 28 December 2026 we met the supplier. Kim took notes and\nwrote:",
        "On page 4 the author wrote:",
        "    On Monday the office is closed",
        "On Monday, 4 January 2027\nthe office is closed",
        "On 30 December 2026 we sent the offer.\n\nKim wrote:",
    ],
)
def test_a_sentence_that_begins_with_on_is_text(start: str) -> None:
    body = f"{start}\n\nPlease sign the contract by 1 January 2027."
    assert triaged(body).action_items == ["Please sign the contract by 1 January 2027."]
    assert clean_body(body) == body.strip().replace("    On", "On")


def test_text_below_a_wrapped_heading_and_its_marked_quote_is_read() -> None:
    body = f"{OWN}\n\n{SENT.replace(' <bob', chr(10) + '<bob')}\n{quoted(OLD)}\nPlease call me.\n"
    assert triaged(body).action_items == ["Please call me."]


def test_a_wrapped_heading_ends_a_signature_in_a_forward() -> None:
    body = f"FYI\n-- \nAnn\n\n  {SENT.replace(' <bob', chr(10) + '<bob')}\n\nPlease sign it.\n"
    assert triaged(body, subject="Fwd: lunch").action_items[-1].endswith("Please sign it.")
