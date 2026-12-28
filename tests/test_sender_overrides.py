from __future__ import annotations

import tomllib

import pytest

from inbox_triage.models import Classification, Email
from inbox_triage.parser import parse_bytes
from inbox_triage.pipeline import triage_email
from inbox_triage.rules import RuleClassifier, RuleConfigError, RuleSet, parse_rules

from .conftest import make_email

VIP = """
[[sender_overrides]]
name = "vip"
addresses = ["Ceo@Example.com"]
priority = 30
[[sender_overrides]]
name = "partner"
domains = ["example.com"]
category = "partners"
"""


def rules(text: str = VIP) -> RuleSet:
    return parse_rules(tomllib.loads(text))


def matched(from_header: bytes, ruleset: RuleSet | None = None) -> str | None:
    email = parse_bytes(b"From: " + from_header + b"\n\nhi", "s")
    found = (ruleset or rules()).override_for(email)
    return found.override.name if found else None


@pytest.mark.parametrize(
    ("from_header", "expected"),
    [
        (b"The Boss <CEO@example.COM>", "vip"),
        (b"ceo@example.com (The Boss)", "vip"),
        (b"Someone <someone@example.com>", "partner"),
        # Only the whole domain matches.
        (b"a@evil-example.com", None),
        (b"a@example.com.evil.example", None),
        (b"a@mail.example.com", None),
        (b"ceo@example.com.evil.example", None),
        # A display name, in any notation, is not the address.
        (b'"ceo@example.com" <evil@evil.example>', None),
        (b"ceo@example.com <evil@evil.example>", None),
        (b"<ceo@example.com> <evil@evil.example>", None),
        (b"evil@evil.example (ceo@example.com)", None),
        (b"=?utf-8?q?ceo=40example=2Ecom=2C?= <evil@evil.example>", None),
        (b"=?utf-8?b?PGNlb0BleGFtcGxlLmNvbT4=?= <evil@evil.example>", None),
        (b'"ceo@example.com"@evil.example', None),
        # Several authors: every one of them must match.
        (b"ceo@example.com, Boss <evil@evil.example>", None),
        (b"ceo@example.com\nFrom: evil@evil.example", None),
        (b"ceo@example.com, other@example.com", "partner"),
        (b"", None),
    ],
)
def test_matching_uses_the_parsed_address(from_header: bytes, expected: str | None) -> None:
    assert matched(from_header) == expected


def test_address_beats_domain_regardless_of_order() -> None:
    first, second = VIP.strip().split("[[sender_overrides]]")[1:]
    swapped = rules(f"[[sender_overrides]]{second}\n[[sender_overrides]]{first}")
    assert matched(b"ceo@example.com", swapped) == "vip"


def triaged(email: Email, ruleset: RuleSet, classifier: object | None = None) -> Classification:
    return triage_email(email, classifier or RuleClassifier(ruleset), ruleset).classification  # type: ignore[arg-type]


def test_priority_adjustment_is_explained() -> None:
    result = triaged(make_email(sender="ceo@example.com"), rules())
    assert (result.category, result.priority) == ("personal", 60)
    assert result.reasons == [
        "no rule matched; default category 'personal'",
        "sender override 'vip' (address ceo@example.com): +30 priority",
    ]


def test_fixed_category_sets_the_category_priority() -> None:
    ruleset = rules(VIP + "[category_priority]\npartners = 40\n")
    result = triaged(make_email(), ruleset)
    assert (result.category, result.priority) == ("partners", 70)
    assert result.reasons[-1] == "sender override 'partner' (domain example.com): category 'partners'"
    # An LLM must not be able to hand this category to other senders.
    assert "partners" not in ruleset.categories


def test_negative_adjustment_is_applied_after_the_bonuses() -> None:
    ruleset = rules('[[sender_overrides]]\nname = "mute"\naddresses = "sam@example.com"\npriority = -100\n')
    result = triaged(make_email(body="Please reply today."), ruleset)
    assert result.priority == 0
    assert result.reasons[-1].endswith("-100 priority")


def test_override_applies_to_other_classifiers() -> None:
    class Llm:
        def classify(self, email: Email) -> Classification:
            return Classification("personal", 50, ["llm: x"], source="llm")

    both = rules(
        '[[sender_overrides]]\nname = "o"\ndomains = "@example.com"\npriority = 5\ncategory = "work"\n'
    )
    result = triaged(make_email(), both, Llm())
    assert (result.category, result.priority) == ("work", 55)
    assert result.reasons == [
        "llm: x",
        "sender override 'o' (domain example.com): category 'work'",
        "sender override 'o' (domain example.com): +5 priority",
    ]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("addresses = ['a@example.com']\npriority = 1", "missing 'name'"),
        ("name = 'x'\npriority = 1", "needs 'addresses' or 'domains'"),
        ("name = 'x'\naddresses = ['a@example.com']", "needs a non-zero 'priority' or a 'category'"),
        ("name = 'x'\naddresses = ['The Boss']\npriority = 1", "not an address"),
        ("name = 'x'\naddresses = []\npriority = 1", "non-empty"),
        ("name = 'x'\ndomains = ['*.example.com']\npriority = 1", "not a domain"),
        ("name = 'x'\ndomains = ['example.com']\npriority = '1'", "integer"),
        ("name = 'x'\ndomains = ['example.com']\ncategory = 3", "'category'"),
        ("name = 'x'\ndomain = 'example.com'\npriority = 1", "unknown key 'domain'"),
    ],
)
def test_invalid_overrides_are_rejected(body: str, message: str) -> None:
    with pytest.raises(RuleConfigError, match=message):
        rules(f"[[sender_overrides]]\n{body}\n")


def test_duplicate_names_and_wrong_shape_are_rejected() -> None:
    with pytest.raises(RuleConfigError, match="unique"):
        rules(VIP.replace("partner", "vip", 1))
    with pytest.raises(RuleConfigError, match="array of tables"):
        rules("[sender_overrides]\nname = 'x'\n")
