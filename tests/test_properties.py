"""Property-based tests: what must hold for any input, not only the examples."""

from __future__ import annotations

import contextlib
import io
import re
import tomllib
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

import pytest
from hypothesis import given
from hypothesis import strategies as st

from inbox_triage.cli import main
from inbox_triage.digest import build_digest, render_markdown
from inbox_triage.extract import extract_action_items, extract_dates, extract_due_dates
from inbox_triage.html_digest import render_html
from inbox_triage.models import Email
from inbox_triage.parser import html_to_text, load_path, parse_bytes
from inbox_triage.pipeline import triage, triage_email
from inbox_triage.rules import RuleClassifier, RuleConfigError, RuleSet, load_rules, parse_rules
from inbox_triage.text import clean_inline

# --- strategies ------------------------------------------------------------------

_HEADER_NAMES = [
    "From", "To", "Subject", "Date", "Message-ID", "In-Reply-To", "References",
    "Content-Type", "Content-Transfer-Encoding", "Content-Disposition", "MIME-Version",
    "List-Unsubscribe", "Importance", "X-Odd",
]  # fmt: skip
_HEADER_VALUES = st.one_of(
    st.text(max_size=60),
    st.binary(max_size=40).map(lambda b: b.decode("latin-1")),
    st.sampled_from(
        [
            "Sam <sam@example.com>", "<", '"unterminated <a@example.com', "a@b, c@d;",
            "=?utf-8?B?4pyT?= <x@example.org>", "=?bogus?Q?=ZZ?=", "=?utf-8?B?!!!?=",
            "Mon, 28 Dec 2026 08:12:00 +0000", "31 Feb 2026 25:61:00 +9999", "0",
            "Tue, 1 Jan 0001 00:00:00 -2359", "Fri, 31 Dec 9999 23:59:59 -2359",
            "text/plain; charset=utf-8", "text/html; charset=nope", "multipart/mixed",
            'multipart/mixed; boundary="b"', "multipart/alternative; boundary=b",
            "message/rfc822", "base64", "quoted-printable", "x-unknown",
            'attachment; filename="a.pdf"', "attachment; filename*=utf-8''%ff%fe", "inline; filename=",
            "<id@example.com>", "<<>>",
        ]
    ),
)  # fmt: skip
_BODIES = st.one_of(
    st.binary(max_size=300),
    st.text(max_size=200).map(lambda t: t.encode("utf-8", "replace")),
    st.sampled_from(
        [
            b"--b\r\nContent-Type: text/plain\r\n\r\nhi\r\n--b\r\nContent-Type: text/html\r\n\r\n<p>x\r\n--b--",
            b"--b\nContent-Type: multipart/mixed; boundary=b\n\n--b\n\n--b--\n--b--",
            b"--b\nContent-Type: message/rfc822\n\nFrom: a@b\n\nbody\n--b--",
            b"<html><script>x</script><p>Hello<br>there</p>",
            b"=?=\n=ZZ=\n",
            b"////\n====\n",
        ]
    ),
)  # fmt: skip


@st.composite
def raw_messages(draw: st.DrawFn) -> bytes:
    """A message that is more or less RFC 5322: headers, a blank line, a body."""
    headers = draw(st.lists(st.tuples(st.sampled_from(_HEADER_NAMES), _HEADER_VALUES), max_size=8))
    newline = draw(st.sampled_from([b"\n", b"\r\n"]))
    head = newline.join(
        f"{name}: {value}".encode("utf-8", "replace")
        for name, value in headers
    )
    return head + newline + newline + draw(_BODIES)


_WORDS = st.sampled_from(
    [
        "urgent", "invoice", "please review", "unsubscribe", "you have won", "!!!", "by Friday",
        "due 5 January", "tomorrow", "2026-12-30", "could you", "Amount due", "ASAP", "hello",
        "<b>", "&amp;", '"', "'", "`", "|", "\n", "\x1b[31m", "\u202e", "</title>", "-->",
    ]
)  # fmt: skip
_PROSE = st.lists(st.one_of(_WORDS, st.text(max_size=12)), max_size=12).map(" ".join)
_DATES = st.one_of(
    st.none(),
    st.datetimes(min_value=datetime(1, 1, 2), max_value=datetime(9999, 12, 30)),
    st.datetimes(
        min_value=datetime(1, 1, 2),
        max_value=datetime(9999, 12, 30),
        timezones=st.sampled_from([timezone.utc, timezone(timedelta(hours=-12)), timezone(timedelta(hours=14))]),
    ),
)


@st.composite
def emails(draw: st.DrawFn) -> Email:
    address = draw(st.one_of(st.just("sam@example.com"), st.text(max_size=20)))
    return Email(
        id=draw(st.text(max_size=20)),
        source=draw(st.text(max_size=20)),
        subject=draw(_PROSE),
        sender_name=draw(st.text(max_size=20)),
        sender_address=address,
        recipients=(),
        date=draw(_DATES),
        body=draw(_PROSE),
        headers=draw(
            st.dictionaries(
                st.sampled_from(["message-id", "references", "in-reply-to", "list-id"]),
                st.text(max_size=30),
                max_size=3,
            )
        ),
        attachments=tuple(draw(st.lists(st.text(max_size=20), max_size=2))),
        from_addresses=(address,) if "@" in address else (),
    )


# --- the parser ------------------------------------------------------------------


@given(raw=st.one_of(st.binary(max_size=400), raw_messages()))
def test_the_parser_never_raises_and_returns_clean_text(raw: bytes) -> None:
    email = parse_bytes(raw, source="generated")
    assert email.source == "generated"
    assert email.id
    assert email.subject == " ".join(email.subject.split()) and email.subject
    assert email.date is None or isinstance(email.date, datetime)
    for text in (email.subject, email.body, email.sender_name, email.sender_address, email.id):
        text.encode("utf-8")  # no lone surrogates: the digest can always be written
    for name, value in email.headers.items():
        assert name == name.lower()
        value.encode("utf-8")
    for address in (*email.recipients, *email.from_addresses):
        assert "@" in address and address == address.lower()
    for name in email.attachments:
        assert name and "\n" not in name


@given(raws=st.lists(st.one_of(st.binary(max_size=200), raw_messages()), min_size=1, max_size=4))
def test_every_file_becomes_a_message_or_a_recorded_skip(
    raws: list[bytes], tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("generated")
    for index, raw in enumerate(raws):
        (folder / f"m{index}.eml").write_bytes(raw)
    skipped: list[str] = []
    loaded = load_path(folder, lambda source, exc: skipped.append(source))
    assert len(loaded) + len(skipped) == len(raws)
    assert sorted([e.source for e in loaded] + skipped) == sorted(
        (folder / f"m{index}.eml").as_posix() for index in range(len(raws))
    )


@given(raws=st.lists(raw_messages(), min_size=1, max_size=4))
def test_a_generated_mbox_never_stops_the_run(
    raws: list[bytes], tmp_path_factory: pytest.TempPathFactory
) -> None:
    box = tmp_path_factory.mktemp("generated") / "mail.mbox"
    box.write_bytes(b"".join(b"From sender@example.com Mon Dec 28 08:00:00 2026\n" + raw + b"\n\n" for raw in raws))
    skipped: list[str] = []
    loaded = load_path(box, lambda source, exc: skipped.append(source))
    assert len(loaded) + len(skipped) >= 1
    assert all(email.source.startswith(box.as_posix() + "#") for email in loaded)


@given(html=st.text(max_size=300))
def test_html_to_text_never_raises_and_leaves_no_blank_runs(html: str) -> None:
    text = html_to_text(html)
    assert "\n\n\n" not in text
    assert text == text.strip()


# --- dates -----------------------------------------------------------------------

_REFERENCES = st.one_of(st.none(), st.dates())
_MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
]  # fmt: skip


@given(text=st.one_of(st.text(max_size=200), _PROSE), reference=_REFERENCES)
def test_date_extraction_never_raises_and_quotes_its_source(
    text: str, reference: date | None
) -> None:
    mentions = extract_dates(text, reference)
    due = extract_due_dates(text, reference)
    assert len({m.date for m in mentions}) == len(mentions)
    for mention in mentions:
        assert type(mention.date) is date
        assert mention.text and mention.text in text
    assert {m.date for m in due} <= {m.date for m in mentions}
    if reference is None:  # nothing relative can be resolved without a sent date
        for mention in mentions:
            assert re.search(r"\d{4}", mention.text)
    extract_action_items(text)


@given(
    day=st.integers(0, 39),
    month=st.integers(1, 12),
    year=st.integers(0, 9999),
    form=st.sampled_from(["iso", "day-month", "month-day"]),
    reference=_REFERENCES,
)
def test_an_impossible_date_is_never_returned(
    day: int, month: int, year: int, form: str, reference: date | None
) -> None:
    name = _MONTH_NAMES[month - 1]
    if form != "iso":
        year = 1960 + year % 140  # another number behind a written date is not its year
    if form == "iso":
        text = f"The deadline is {year:04d}-{month:02d}-{day:02d}."
    elif form == "day-month":
        text = f"The deadline is {day} {name} {year:04d}."
    else:
        text = f"The deadline is {name} {day}, {year:04d}."
    try:
        real = date(year, month, day)
    except ValueError:
        real = None
    found = [m.date for m in extract_dates(text, reference)]
    assert found == ([real] if real else [])


@given(
    reference=st.dates(min_value=date(1, 3, 1), max_value=date(9998, 12, 31)),
    day=st.integers(1, 31),
    month=st.integers(1, 12),
    word=st.sampled_from(["today", "tomorrow", "Monday", "friday", "Sunday"]),
)
def test_relative_and_yearless_dates_stay_near_the_sent_date(
    reference: date, day: int, month: int, word: str
) -> None:
    for mention in extract_dates(f"Send it {word}.", reference):
        assert 0 <= (mention.date - reference).days <= 7
    name = _MONTH_NAMES[month - 1]
    for mention in extract_dates(f"Send it on {day} {name}, please.", reference):
        assert (mention.date.month, mention.date.day) == (month, day)
        assert -60 <= (mention.date - reference).days <= 366 * 8  # 29 February can be years away


# --- priority --------------------------------------------------------------------

_BIG = st.integers(-(10**9), 10**9)


@st.composite
def rulesets(draw: st.DrawFn) -> RuleSet:
    categories = ["urgent", "invoice", "newsletter", "personal", draw(st.text(min_size=1, max_size=5))]
    rules = [
        {
            "name": f"rule-{index}",
            "category": draw(st.sampled_from(categories)),
            "weight": draw(st.integers(-5, 5)),
            "priority": draw(_BIG),
            "match": {"text_contains": draw(st.lists(_WORDS.filter(str.strip), min_size=1, max_size=3))},
        }
        for index in range(draw(st.integers(0, 4)))
    ]
    data = {
        "settings": {
            "default_category": draw(st.sampled_from(categories)),
            "base_priority": draw(_BIG),
            "category_order": draw(st.lists(st.sampled_from(categories), unique=True)),
            "no_bonus_categories": draw(st.lists(st.sampled_from(categories), max_size=2)),
            "action_item_bonus": draw(_BIG),
            "action_item_bonus_cap": draw(_BIG),
            "deadline_bonus": draw(_BIG),
            "deadline_window_days": draw(_BIG),
        },
        "category_priority": {name: draw(_BIG) for name in draw(st.lists(st.sampled_from(categories)))},
        "rules": rules,
        "sender_overrides": draw(
            st.lists(
                st.fixed_dictionaries(
                    {"domains": st.just(["example.com"]), "priority": _BIG.filter(bool)},
                    optional={"category": st.sampled_from(categories)},
                ).map(lambda d: {"name": "known", **d}),
                max_size=1,
            )
        ),
    }
    return parse_rules(data)


@given(email=emails(), ruleset=st.one_of(st.just(load_rules()), rulesets()))
def test_priority_is_always_a_whole_number_from_0_to_100(email: Email, ruleset: RuleSet) -> None:
    result = triage_email(email, RuleClassifier(ruleset), ruleset)
    priority = result.classification.priority
    assert type(priority) is int and 0 <= priority <= 100
    assert result.classification.category in {*ruleset.categories, *(o.category for o in ruleset.sender_overrides)}
    assert result.classification.reasons


# --- rule files ------------------------------------------------------------------

_KEYS = st.sampled_from(
    [
        "settings", "rules", "sender_overrides", "category_priority", "name", "category", "weight",
        "priority", "match", "subject_contains", "body_contains", "text_contains", "from_contains",
        "from_domain", "has_header", "header_contains", "subject_regex", "text_regex",
        "subject_all_caps", "has_attachment", "attachment_name_contains", "addresses", "domains",
        "default_category", "base_priority", "category_order", "no_bonus_categories",
        "action_item_bonus", "action_item_bonus_cap", "deadline_bonus", "deadline_window_days",
        "other", "",
    ]
)  # fmt: skip
_SCALARS = st.one_of(
    st.booleans(),
    st.integers(-(2**70), 2**70),
    st.floats(),
    st.text(max_size=8),
    st.sampled_from(["urgent", "a@example.com", "example.com", "(", "[a-", "(?P<n>.)(?P<n>.)", "*", " "]),
    st.dates(),
)
_TOML_VALUES = st.recursive(
    _SCALARS,
    lambda children: st.one_of(st.lists(children, max_size=3), st.dictionaries(_KEYS, children, max_size=5)),
    max_leaves=25,
)


@given(data=st.dictionaries(_KEYS, _TOML_VALUES, max_size=5))
def test_any_rules_data_is_accepted_or_refused_with_a_clear_error(data: dict[str, object]) -> None:
    try:
        ruleset = parse_rules(data)
    except RuleConfigError as exc:
        assert str(exc).strip()
        return
    # What was accepted must also work.
    triage_email(_SAMPLE, RuleClassifier(ruleset), ruleset)


_SAMPLE = Email(
    id="<p@example.com>",
    source="generated",
    subject="URGENT: invoice 12 attached",
    sender_name="Sam",
    sender_address="sam@example.com",
    recipients=(),
    date=datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc),
    body="Could you pay by Friday? Amount due: 12.",
    headers={"importance": "high"},
    attachments=("invoice.pdf",),
)

_TOML_PIECES = st.sampled_from(
    [
        "[settings]\n", "[[rules]]\n", "[rules.match]\n", "[[sender_overrides]]\n",
        "[category_priority]\n", 'name = "a"\n', 'category = "urgent"\n', "weight = 2\n",
        "weight = 2.5\n", 'weight = "2"\n', "priority = 99999999999999999999\n",
        'subject_contains = ["urgent"]\n', "subject_contains = []\n", 'subject_contains = ""\n',
        'subject_regex = "("\n', "subject_regex = '(a+)+$'\n", "has_attachment = 1\n",
        "header_contains = { Importance = 1 }\n", 'header_contains = "x"\n', "match = 3\n",
        'addresses = ["sam@example.com"]\n', 'addresses = ["nope"]\n', 'domains = ["*"]\n',
        "base_priority = true\n", 'category_order = "urgent"\n', "rules = 1\n", "settings = []\n",
        "sender_overrides = {}\n", 'unknown_key = "x"\n', "= broken\n", '"\n', "\ufeff", "\x00",
    ]
)  # fmt: skip


@given(text=st.one_of(st.text(max_size=120), st.lists(_TOML_PIECES, max_size=10).map("".join)))
def test_a_rules_file_gives_a_ruleset_or_one_error_line_never_a_traceback(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    folder = tmp_path_factory.mktemp("rules")
    rules = folder / "rules.toml"
    rules.write_text(text, encoding="utf-8", errors="replace", newline="\n")
    (folder / "one.eml").write_bytes(b"From: sam@example.com\nSubject: urgent\n\nhello\n")
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        code = main(
            ["run", str(folder / "one.eml"), "--out", str(folder / "o.md"), "--rules", str(rules), "--quiet"]
        )
    errors = stderr.getvalue()
    assert "Traceback" not in errors
    if code == 0:
        assert (folder / "o.md").exists()
    else:
        assert code == 2
        lines = errors.strip().splitlines()
        assert len(lines) == 1 and lines[0].startswith("inbox-triage: error: invalid rules file: ")
    try:  # the command line and the library agree on what is valid
        tomllib.loads(rules.read_text(encoding="utf-8-sig"))
        valid_toml = True
    except tomllib.TOMLDecodeError:
        valid_toml = False
    assert valid_toml or code == 2


# --- the digests -----------------------------------------------------------------

_ALLOWED_TAGS = {
    "html", "head", "meta", "title", "style", "body", "h1", "h2", "h3", "h4", "p", "code", "ul",
    "li", "table", "thead", "tbody", "tr", "th", "td", "a", "span", "em", "bdi", "article", "dl",
    "dt", "dd",
}  # fmt: skip
_ALLOWED_ATTRIBUTES = {
    "html": {"lang"}, "meta": {"charset", "http-equiv", "content", "name"}, "a": {"href"},
    "td": {"class"}, "th": {"class"}, "span": {"class"}, "article": {"id"},
}  # fmt: skip


class _Audit(HTMLParser):
    """Record every tag, attribute and piece of text a browser would see."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self.text: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.depth += tag not in ("meta",)
        if tag not in _ALLOWED_TAGS:
            self.problems.append(f"tag <{tag}>")
        for name, value in attrs:
            if name not in _ALLOWED_ATTRIBUTES.get(tag, set()):
                self.problems.append(f"attribute {name} on <{tag}>")
            if name == "href" and not re.fullmatch(r"#m\d+", value or ""):
                self.problems.append(f"link to {value!r}")
            if name == "class" and value not in ("n", "overdue", "today", "upcoming"):
                self.problems.append(f"class {value!r}")
            if name == "id" and not re.fullmatch(r"m\d+", value or ""):
                self.problems.append(f"id {value!r}")

    def handle_endtag(self, tag: str) -> None:
        self.depth -= 1

    def handle_comment(self, data: str) -> None:
        self.problems.append("comment")

    def handle_decl(self, decl: str) -> None:
        if decl != "DOCTYPE html":
            self.problems.append(f"declaration {decl!r}")

    def handle_pi(self, data: str) -> None:
        self.problems.append("processing instruction")

    def unknown_decl(self, data: str) -> None:
        self.problems.append("unknown declaration")

    def handle_data(self, data: str) -> None:
        self.text.append(data)


@given(
    messages=st.lists(emails(), min_size=1, max_size=4),
    skipped=st.lists(st.tuples(st.text(max_size=20), _PROSE), max_size=2),
    source=_PROSE,
)
def test_the_html_digest_escapes_everything_that_comes_from_mail(
    messages: list[Email], skipped: list[tuple[str, str]], source: str
) -> None:
    ruleset = load_rules()
    results = triage(messages, RuleClassifier(ruleset), ruleset)
    digest = build_digest(
        results, date(2026, 12, 28), source, skipped=skipped, duplicates=[(messages[0], messages[-1])]
    )
    page = render_html(digest)
    audit = _Audit()
    audit.feed(page)
    audit.close()
    assert audit.problems == []
    assert audit.depth == 0  # nothing from a message opened or closed an element
    assert page.count("<script") == 0 and page.count("<style>") == 1
    seen = " ".join("".join(audit.text).split())
    for result in results:
        shown = clean_inline(result.email.subject)
        assert shown in seen  # escaped, not lost
    render_markdown(digest)  # never raises either
