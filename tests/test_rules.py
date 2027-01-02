from __future__ import annotations

from pathlib import Path

import pytest

from inbox_triage.parser import load_path
from inbox_triage.rules import (
    RuleClassifier,
    RuleConfigError,
    _build_predicate,
    load_rules,
    parse_rules,
)

from .conftest import make_email


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("01-urgent-outage.eml", "urgent"),
        ("02-review-request.eml", "action-needed"),
        ("03-invoice.eml", "invoice"),
        ("04-newsletter.eml", "newsletter"),
        ("05-prize-spam.eml", "spam-like"),
        ("06-personal.eml", "personal"),
        ("07-vpn-certificate.eml", "action-needed"),
    ],
)
def test_default_rules_on_samples(samples_dir: Path, filename: str, expected: str) -> None:
    (email,) = load_path(samples_dir / filename)
    assert RuleClassifier().classify(email).category == expected


def test_reasons_name_every_matched_rule() -> None:
    result = RuleClassifier().classify(
        make_email(subject="Urgent: server outage", body="Please respond immediately.")
    )
    assert result.category == "urgent"
    assert result.source == "rules"
    assert "urgent-subject (+4 urgent)" in result.reasons
    assert "urgent-body (+2 urgent)" in result.reasons
    # base 30 + urgent 45 + rule priority 5
    assert result.priority == 80


def test_no_match_uses_default_category() -> None:
    result = RuleClassifier().classify(make_email())
    assert result.category == "personal"
    assert result.priority == 40
    assert result.reasons == ["no rule matched; default category 'personal'"]


def test_keywords_match_whole_words_only() -> None:
    result = RuleClassifier().classify(
        make_email(subject="Notes on the insurgent novel", body="A critically acclaimed book.")
    )
    assert result.category == "personal"


def test_spam_outranks_urgent_wording() -> None:
    result = RuleClassifier().classify(
        make_email(subject="URGENT WINNER NOTICE", body="You have won! Act now, this is urgent.")
    )
    assert result.category == "spam-like"
    assert result.priority == 0


def _ruleset(match: str, extra: str = ""):
    return parse_rules_from_text(
        f"""
[settings]
default_category = "other"
base_priority = 10
category_order = ["a", "b", "other"]
[category_priority]
a = 20
{extra}
[[rules]]
name = "r1"
category = "a"
weight = 2
priority = 7
[rules.match]
{match}
"""
    )


def parse_rules_from_text(text: str):
    import tomllib

    return parse_rules(tomllib.loads(text))


@pytest.mark.parametrize(
    ("match", "email_kwargs", "expected"),
    [
        ('subject_contains = ["budget"]', {"subject": "Budget review"}, True),
        ('subject_contains = ["budget"]', {"body": "budget"}, False),
        ('body_contains = "per diem"', {"body": "Your per diem is ready"}, True),
        ('from_contains = ["hr@"]', {"sender": "hr@example.com"}, True),
        ('from_domain = ["example.org"]', {"sender": "a@mail.example.org"}, True),
        ('from_domain = ["example.org"]', {"sender": "a@notexample.org"}, False),
        ('has_header = ["X-Ticket"]', {"headers": {"X-Ticket": "42"}}, True),
        ('subject_regex = "^\\\\[JIRA-\\\\d+\\\\]"', {"subject": "[JIRA-12] broken"}, True),
        ('text_regex = "ticket #\\\\d+"', {"body": "see Ticket #77"}, True),
        ("subject_all_caps = true", {"subject": "READ THIS NOW"}, True),
        ("subject_all_caps = true", {"subject": "Read this now"}, False),
        ("has_attachment = true", {"attachments": ("a.pdf",)}, True),
        ("has_attachment = false", {"attachments": ("a.pdf",)}, False),
        ('attachment_name_contains = ["report"]', {"attachments": ("Q4-Report.xlsx",)}, True),
    ],
)
def test_each_condition(match: str, email_kwargs: dict, expected: bool) -> None:
    result = RuleClassifier(_ruleset(match)).classify(make_email(**email_kwargs))
    assert (result.category == "a") is expected
    assert result.priority == (37 if expected else 10)


def test_conditions_in_one_rule_are_anded() -> None:
    ruleset = _ruleset('subject_contains = ["budget"]\nhas_attachment = true')
    classifier = RuleClassifier(ruleset)
    assert classifier.classify(make_email(subject="budget")).category == "other"
    assert classifier.classify(make_email(subject="budget", attachments=("x.csv",))).category == "a"


def test_tie_is_broken_by_category_order() -> None:
    ruleset = parse_rules_from_text(
        """
[settings]
category_order = ["b", "a"]
[[rules]]
name = "a-rule"
category = "a"
weight = 2
[rules.match]
subject_contains = ["x"]
[[rules]]
name = "b-rule"
category = "b"
weight = 2
[rules.match]
subject_contains = ["x"]
"""
    )
    assert RuleClassifier(ruleset).classify(make_email(subject="x")).category == "b"
    assert ruleset.categories == ("b", "a", "personal")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[[rules]]\ncategory = "a"\n[rules.match]\nsubject_contains = ["x"]', "missing 'name'"),
        ('[[rules]]\nname = "r"\n[rules.match]\nsubject_contains = ["x"]', "missing 'category'"),
        ('[[rules]]\nname = "r"\ncategory = "a"', "non-empty"),
        ('[[rules]]\nname = "r"\ncategory = "a"\n[rules.match]\nsmells_like = ["x"]', "unknown condition"),
        ('[[rules]]\nname = "r"\ncategory = "a"\n[rules.match]\ntext_regex = "("', "regular expression"),
        ('[[rules]]\nname = "r"\ncategory = "a"\nweight = "big"\n[rules.match]\nhas_attachment = true', "integer"),
    ],
)
def test_invalid_config_is_rejected(text: str, message: str) -> None:
    with pytest.raises(RuleConfigError, match=message):
        parse_rules_from_text(text)


def test_load_rules_from_file_and_bad_toml(tmp_path: Path) -> None:
    good = tmp_path / "rules.toml"
    good.write_text(
        '[[rules]]\nname = "vip"\ncategory = "vip"\n[rules.match]\nfrom_domain = ["example.com"]\n',
        encoding="utf-8",
    )
    assert RuleClassifier(load_rules(good)).classify(make_email()).category == "vip"

    bad = tmp_path / "bad.toml"
    bad.write_text("[[rules", encoding="utf-8")
    with pytest.raises(RuleConfigError, match="invalid TOML"):
        load_rules(bad)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("settings = 3", "'settings' must be a table"),
        ("rules = [1]", "rule #1: must be a table"),
        ("category_priority = 3", "'category_priority' must be a table"),
        ('[settings]\ncategory_order = "urgent"', "'category_order' must be a list"),
        ("[settings]\nno_bonus_categories = 3", "'no_bonus_categories' must be a list"),
        ('[settings]\ndefault_category = ["a"]', "'default_category'"),
        ('[[rules]]\nname = "r"\ncategory = "a"\n[rules.match]\nsubject_contains = [""]', "non-empty"),
        ('[[rules]]\nname = "r"\ncategory = "a"\n[rules.match]\nfrom_contains = " "', "non-empty"),
    ],
)
def test_wrong_types_and_empty_terms_are_rejected(text: str, message: str) -> None:
    with pytest.raises(RuleConfigError, match=message):
        parse_rules_from_text(text)


def test_rules_file_encoding(tmp_path: Path) -> None:
    path = tmp_path / "rules.toml"
    path.write_bytes(b"\xef\xbb\xbf[settings]\nbase_priority = 3\n")  # as saved by Notepad
    assert load_rules(path).base_priority == 3
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(RuleConfigError, match="not UTF-8"):
        load_rules(path)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("get it back as soon as\npossible", True),
        ("get it back as soon  \n  as possible", True),  # an indented line, blanks at the line end
        ("get it back as soon\u00a0as possible", True),
        ("get it back as soon\n\nas possible", False),  # a new paragraph
        ("get it back assoonas possible", False),
    ],
)
def test_a_phrase_may_be_wrapped_over_two_lines(body: str, expected: bool) -> None:
    result = RuleClassifier(_ruleset('body_contains = "as soon as possible"')).classify(make_email(body=body))
    assert (result.category == "a") is expected


@pytest.mark.parametrize(
    ("body", "category"),
    [
        ("the server is down, we have to get it back as soon as\npossible", "urgent"),
        ("before you travel you\nmust renew the certificate", "action-needed"),
        ("when you have a minute, could\nyou look at the draft", "action-needed"),
        ("if all is well please\nconfirm the order", "action-needed"),
        ("the figures for December, with a total\ndue of EUR 1,200.00", "invoice"),
        ("reply with your name and your bank account\ndetails", "spam-like"),
    ],
)
def test_the_default_rules_read_over_a_wrapped_line(body: str, category: str) -> None:
    wrapped = RuleClassifier().classify(make_email(body=body))
    assert wrapped.category == category
    assert wrapped.reasons == RuleClassifier().classify(make_email(body=body.replace("\n", " "))).reasons


def test_a_pattern_in_a_rules_file_keeps_its_meaning() -> None:
    wrapped = make_email(body="your purchase\norder")
    assert RuleClassifier(_ruleset("text_regex = 'purchase order'")).classify(wrapped).category == "other"
    assert RuleClassifier(_ruleset(r"text_regex = 'purchase\sorder'")).classify(wrapped).category == "a"


@pytest.mark.parametrize(
    ("subject", "body", "category"),
    [
        ("Urgent: stop payment of the invoice", "No goods were delivered.", "urgent"),
        ("Reminder: please review the invoice", "No rush, but could you look at it?", "action-needed"),
        ("My account total", "due to the holidays I am late", "personal"),
        ("He won the", "lottery", "spam-like"),  # a whole phrase in the body still counts
        ("Invoice no. 12", "Hello", "invoice"),
    ],
)
def test_no_phrase_runs_from_the_subject_into_the_body(subject: str, body: str, category: str) -> None:
    result = RuleClassifier().classify(make_email(subject=subject, body=body))
    assert result.category == category
    parted = RuleClassifier().classify(make_email(subject=subject, body=f"-\n\n{body}"))
    assert result.reasons == parted.reasons


@pytest.mark.parametrize(
    ("match", "subject", "body", "expected"),
    [
        ('text_contains = "purchase order"', "Your purchase", "order is here", False),
        ('text_contains = "purchase order"', "Your purchase order", "is here", True),
        ('text_contains = "purchase order"', "Your purchase", "order: one purchase order", True),
        (r"text_regex = 'purchase\sorder'", "Your purchase", "order is here", False),
        (r"text_regex = 'purchase\sorder'", "Purchase order", "order", True),
        # The first match runs over the end of the subject; a later or shorter one counts.
        (r"text_regex = 'order\s\w+'", "Your order", "came: order 12", True),
        (r"text_regex = '(?s)order.*'", "Your order", "is here", True),
        # "^" and "$" keep their meaning: one text, the subject first.
        ("text_regex = '^hello'", "Hello", "x", True),
        ("text_regex = '^hello'", "x", "Hello", False),
        ("text_regex = 'bye$'", "x", "Good bye", True),
        ("text_regex = 'bye$'", "Good bye", "x", False),
        (r"text_regex = 'order\b'", "Your order", "", True),
    ],
)
def test_where_a_text_condition_may_match(match: str, subject: str, body: str, expected: bool) -> None:
    result = RuleClassifier(_ruleset(match)).classify(make_email(subject=subject, body=body))
    assert (result.category == "a") is expected


@pytest.mark.parametrize("phrase", ["don't miss", "don\u2019t miss"])
@pytest.mark.parametrize("text", ["Don't miss it", "Don\u2019t miss it"])
def test_a_phrase_matches_both_kinds_of_apostrophe(phrase: str, text: str) -> None:
    predicate = _build_predicate("text_contains", phrase)
    assert predicate(make_email(body=text))
    assert not predicate(make_email(body="Dont miss it"))
