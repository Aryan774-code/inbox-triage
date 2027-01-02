"""A small, transparent rule engine configured in TOML.

Rules never hide their work: every matched rule is listed in the
``reasons`` of the resulting :class:`~inbox_triage.models.Classification`.
See ``default_rules.toml`` for the configuration format.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from inbox_triage.extract import is_forward, is_reply, strip_quoted
from inbox_triage.models import Classification, Email

Predicate = Callable[[Email], bool]


class RuleConfigError(ValueError):
    """Raised when a rules file is malformed."""


def _as_list(key: str, value: Any) -> list[str]:
    values = [value] if isinstance(value, str) else value
    if isinstance(values, list) and values:
        # An empty term would match every message.
        if all(isinstance(v, str) and v.strip() for v in values):
            return values
    raise RuleConfigError(f"'{key}' must be a non-empty string or list of strings")


# A space in a phrase: mail programs wrap lines, so one line break may be part of
# it. A blank line ends the paragraph, and with it the phrase.
_PHRASE_SPACE = r"(?:[^\S\n]*\n[^\S\n]*|[^\S\n]+)"


# Phones and word processors write "don\u2019t" for "don't".
_APOSTROPHE = re.compile("['\u2019]")


def _phrase_pattern(terms: list[str]) -> re.Pattern[str]:
    """Match any term as a whole word or phrase.

    Case, line wrapping and the kind of apostrophe make no difference.
    """
    phrases = (
        _APOSTROPHE.sub("['\u2019]", _PHRASE_SPACE.join(map(re.escape, re.split(r"\s+", term))))
        for term in terms
    )
    return re.compile("|".join(rf"(?<!\w){phrase}(?!\w)" for phrase in phrases), re.IGNORECASE)


def _regex(key: str, value: Any) -> re.Pattern[str]:
    if not isinstance(value, str):
        raise RuleConfigError(f"'{key}' must be a string")
    try:
        return re.compile(value, re.IGNORECASE)
    except (re.error, OverflowError, RecursionError) as exc:
        raise RuleConfigError(f"'{key}' is not a valid regular expression: {exc}") from exc


def _as_bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise RuleConfigError(f"'{key}' must be true or false")
    return value


def _is_all_caps(subject: str) -> bool:
    letters = [c for c in subject if c.isalpha()]
    return len(letters) >= 8 and all(c.isupper() for c in letters)


def address_domain(address: str) -> str | None:
    """Return the domain of ``address``, or ``None`` when it has no ``@``.

    A ``From`` such as ``root`` or ``boss.example`` is a local user name, not a
    domain, so it must never match a domain rule.
    """
    local, at, domain = address.rpartition("@")
    return domain if at and local and domain else None


def _header_terms(key: str, value: Any) -> dict[str, list[str]]:
    """Validate ``header_contains = { Importance = "high" }``."""
    if not isinstance(value, dict) or not value:
        raise RuleConfigError(
            f"'{key}' must be a table of header names and text, such as {{ Importance = \"high\" }}"
        )
    wanted: dict[str, list[str]] = {}
    for name, terms in value.items():
        if not name.strip():
            raise RuleConfigError(f"'{key}' has an empty header name")
        wanted[name.strip().lower()] = [t.lower() for t in _as_list(f"{key}.{name}", terms)]
    return wanted


@lru_cache(maxsize=4)  # one message at a time; bodies can be large
def _own_body_text(subject: str, body: str, reply: bool) -> str:
    return strip_quoted(body, forwarded=is_forward(subject, body, reply=reply), reply=reply)


def own_body(email: Email) -> str:
    """Return the part of the body that the rules read.

    Quoted earlier messages are left out, so a short reply is not filed by the
    words of the message it answers. A forward (see
    :func:`~inbox_triage.extract.is_forward`) is read whole: there the earlier
    message is the content.
    """
    return _own_body_text(email.subject, email.body, is_reply(email.subject, email.headers))


def _in_subject_or_body(pattern: re.Pattern[str], email: Email) -> bool:
    """Tell whether ``pattern`` is found in the subject or in the body.

    Both are searched as one text, subject first, so ``^`` is the start of the
    subject and ``$`` the end of the body. A match may not run from one into the
    other: "... the invoice" above "No goods came" is not "invoice no".
    """
    end = len(email.subject)
    text = f"{email.subject}\n{own_body(email)}"
    match = pattern.search(text)
    if match is None or match.start() >= end or match.end() <= end + 1:
        return match is not None
    return bool(pattern.search(text, end) or pattern.search(text, 0, end + 1))


def _build_predicate(key: str, value: Any) -> Predicate:
    """Turn one ``[rules.match]`` entry into a function of the email."""
    if key == "subject_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: bool(pattern.search(e.subject))
    if key == "body_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: bool(pattern.search(own_body(e)))
    if key == "text_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: _in_subject_or_body(pattern, e)
    if key == "from_contains":
        needles = [v.lower() for v in _as_list(key, value)]
        return lambda e: any(n in f"{e.sender_name} {e.sender_address}".lower() for n in needles)
    if key == "from_domain":
        domains = [v.lower().lstrip("@") for v in _as_list(key, value)]

        def from_domain(e: Email) -> bool:
            domain = address_domain(e.sender_address)
            if domain is None:
                return False
            return any(domain == d or domain.endswith("." + d) for d in domains)

        return from_domain
    if key == "has_header":
        names = [v.lower() for v in _as_list(key, value)]
        return lambda e: any(n in e.headers for n in names)
    if key == "header_contains":
        wanted = _header_terms(key, value)
        return lambda e: all(
            any(term in e.headers.get(name, "").lower() for term in terms)
            for name, terms in wanted.items()
        )
    if key == "subject_regex":
        pattern = _regex(key, value)
        return lambda e: bool(pattern.search(e.subject))
    if key == "text_regex":
        pattern = _regex(key, value)
        return lambda e: _in_subject_or_body(pattern, e)
    if key == "subject_all_caps":
        expected = _as_bool(key, value)
        return lambda e: _is_all_caps(e.subject) == expected
    if key == "has_attachment":
        expected = _as_bool(key, value)
        return lambda e: bool(e.attachments) == expected
    if key == "attachment_name_contains":
        needles = [v.lower() for v in _as_list(key, value)]
        return lambda e: any(n in name.lower() for name in e.attachments for n in needles)
    raise RuleConfigError(f"unknown condition '{key}'")


@dataclass(frozen=True)
class Rule:
    """One named rule: if every predicate holds, add ``weight`` to ``category``."""

    name: str
    category: str
    weight: int
    priority: int
    predicates: tuple[Predicate, ...]

    def matches(self, email: Email) -> bool:
        return all(predicate(email) for predicate in self.predicates)


@dataclass(frozen=True)
class SenderOverride:
    """A fixed priority adjustment and/or category for known senders."""

    name: str
    addresses: frozenset[str] = frozenset()
    domains: frozenset[str] = frozenset()
    priority: int = 0
    category: str | None = None


@dataclass(frozen=True)
class OverrideMatch:
    """An override that applies to a message, and what it matched on."""

    override: SenderOverride
    matched: str

    def reason(self, effect: str) -> str:
        """Explain the override in the style of the rule reasons."""
        return f"sender override '{self.override.name}' ({self.matched}): {effect}"


@dataclass(frozen=True)
class RuleSet:
    """A parsed rules file."""

    rules: tuple[Rule, ...]
    default_category: str = "personal"
    base_priority: int = 30
    category_order: tuple[str, ...] = ()
    category_priority: dict[str, int] = field(default_factory=dict)
    no_bonus_categories: frozenset[str] = frozenset()
    action_item_bonus: int = 5
    action_item_bonus_cap: int = 15
    deadline_bonus: int = 10
    deadline_window_days: int = 2
    sender_overrides: tuple[SenderOverride, ...] = ()

    def override_for(self, email: Email) -> OverrideMatch | None:
        """Return the sender override for ``email``, if there is one.

        Only the parsed ``From`` address counts, never the display name, and
        domains must be equal: a subdomain does not match. When ``From`` lists
        several addresses, all of them must match. An address match beats a
        domain match; otherwise the first override in the file wins.
        """
        senders = email.from_addresses or (email.sender_address,)
        for override in self.sender_overrides:
            if override.addresses.issuperset(senders):
                return OverrideMatch(override, f"address {email.sender_address}")
        domains = {address_domain(sender) for sender in senders}
        if None in domains:  # a sender without "@" has no domain to match
            return None
        for override in self.sender_overrides:
            if override.domains.issuperset(domains):
                return OverrideMatch(override, f"domain {address_domain(email.sender_address)}")
        return None

    @property
    def categories(self) -> tuple[str, ...]:
        """All categories the rules can produce, in tie-break order.

        A category used only by a sender override is not listed, so the LLM
        classifier cannot assign it to other senders.
        """
        seen = list(self.category_order)
        for name in [r.category for r in self.rules] + [self.default_category]:
            if name not in seen:
                seen.append(name)
        return tuple(seen)


def _int(table: dict[str, Any], key: str, default: int, where: str) -> int:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleConfigError(f"{where}: '{key}' must be an integer")
    return value


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise RuleConfigError(f"'{key}' must be a table ([{key}])")
    return value


def _names(settings: dict[str, Any], key: str) -> tuple[str, ...]:
    value = settings.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise RuleConfigError(f"[settings]: '{key}' must be a list of strings")
    return tuple(value)


_OVERRIDE_KEYS = {"name", "addresses", "domains", "priority", "category"}
_TOP_LEVEL_KEYS = {"settings", "category_priority", "rules", "sender_overrides"}
_RULE_KEYS = {"name", "category", "weight", "priority", "match"}
_SETTINGS_KEYS = {
    "default_category",
    "base_priority",
    "category_order",
    "no_bonus_categories",
    "action_item_bonus",
    "action_item_bonus_cap",
    "deadline_bonus",
    "deadline_window_days",
}


def _no_unknown_keys(table: dict[str, Any], allowed: set[str], where: str, what: str = "key") -> None:
    """Refuse a misspelt key: it would otherwise be ignored without a word."""
    unknown = sorted(set(table) - allowed)
    if unknown:
        prefix = f"{where}: " if where else ""
        raise RuleConfigError(
            f"{prefix}unknown {what} '{unknown[0]}' (allowed: {', '.join(sorted(allowed))})"
        )


def _parse_override(raw: Any, where: str) -> SenderOverride:
    """Validate one ``[[sender_overrides]]`` table."""
    if not isinstance(raw, dict):
        raise RuleConfigError(f"{where}: must be a table ([[sender_overrides]])")
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise RuleConfigError(f"{where}: missing 'name'")
    where = f"sender override '{name}'"
    _no_unknown_keys(raw, _OVERRIDE_KEYS, where)

    try:
        addresses = _as_list("addresses", raw["addresses"]) if "addresses" in raw else []
        domains = _as_list("domains", raw["domains"]) if "domains" in raw else []
    except RuleConfigError as exc:
        raise RuleConfigError(f"{where}: {exc}") from exc
    if not addresses and not domains:
        raise RuleConfigError(f"{where}: needs 'addresses' or 'domains'")
    addresses = [a.strip().lower() for a in addresses]
    domains = [d.strip().lower().removeprefix("@") for d in domains]
    for address in addresses:
        if not re.fullmatch(r"[^\s<>]+@[^\s<>@]+", address):
            raise RuleConfigError(f"{where}: '{address}' is not an address like name@example.com")
    for domain in domains:
        if not re.fullmatch(r"[^\s<>@*]+", domain):
            raise RuleConfigError(f"{where}: '{domain}' is not a domain like example.com")

    category = raw.get("category")
    if category is not None and (not isinstance(category, str) or not category):
        raise RuleConfigError(f"{where}: 'category' must be a non-empty string")
    priority = _int(raw, "priority", 0, where)
    if category is None and not priority:
        raise RuleConfigError(f"{where}: needs a non-zero 'priority' or a 'category'")
    return SenderOverride(name, frozenset(addresses), frozenset(domains), priority, category)


def parse_rules(data: dict[str, Any]) -> RuleSet:
    """Build a :class:`RuleSet` from decoded TOML data."""
    _no_unknown_keys(data, _TOP_LEVEL_KEYS, "", "table or key")
    settings = _table(data, "settings")
    _no_unknown_keys(settings, _SETTINGS_KEYS, "[settings]")
    raw_rules = data.get("rules", [])
    if not isinstance(raw_rules, list):
        raise RuleConfigError("'rules' must be an array of tables ([[rules]])")

    rules: list[Rule] = []
    names: set[str] = set()
    for index, raw in enumerate(raw_rules, start=1):
        where = f"rule #{index}"
        if not isinstance(raw, dict):
            raise RuleConfigError(f"{where}: must be a table ([[rules]])")
        name = raw.get("name")
        category = raw.get("category")
        if not isinstance(name, str) or not name:
            raise RuleConfigError(f"{where}: missing 'name'")
        where = f"rule '{name}'"
        if name in names:
            raise RuleConfigError(f"{where}: duplicate rule name")
        names.add(name)
        _no_unknown_keys(raw, _RULE_KEYS, where)
        if not isinstance(category, str) or not category:
            raise RuleConfigError(f"{where}: missing 'category'")
        match = raw.get("match")
        if not isinstance(match, dict) or not match:
            raise RuleConfigError(f"{where}: needs a non-empty [rules.match] table")
        try:
            predicates = tuple(_build_predicate(key, value) for key, value in match.items())
        except RuleConfigError as exc:
            raise RuleConfigError(f"{where}: {exc}") from exc
        rules.append(
            Rule(
                name=name,
                category=category,
                weight=_int(raw, "weight", 1, where),
                priority=_int(raw, "priority", 0, where),
                predicates=predicates,
            )
        )

    raw_overrides = data.get("sender_overrides", [])
    if not isinstance(raw_overrides, list):
        raise RuleConfigError("'sender_overrides' must be an array of tables ([[sender_overrides]])")
    overrides = tuple(
        _parse_override(raw, f"sender override #{index}")
        for index, raw in enumerate(raw_overrides, start=1)
    )
    if len({override.name for override in overrides}) != len(overrides):
        raise RuleConfigError("sender override names must be unique")

    default_category = settings.get("default_category", "personal")
    if not isinstance(default_category, str) or not default_category:
        raise RuleConfigError("[settings]: 'default_category' must be a non-empty string")

    category_priority = _table(data, "category_priority")
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in category_priority.values()):
        raise RuleConfigError("[category_priority] values must be integers")

    return RuleSet(
        rules=tuple(rules),
        default_category=default_category,
        base_priority=_int(settings, "base_priority", 30, "[settings]"),
        category_order=_names(settings, "category_order"),
        category_priority=dict(category_priority),
        no_bonus_categories=frozenset(_names(settings, "no_bonus_categories")),
        action_item_bonus=_int(settings, "action_item_bonus", 5, "[settings]"),
        action_item_bonus_cap=_int(settings, "action_item_bonus_cap", 15, "[settings]"),
        deadline_bonus=_int(settings, "deadline_bonus", 10, "[settings]"),
        deadline_window_days=_int(settings, "deadline_window_days", 2, "[settings]"),
        sender_overrides=overrides,
    )


def load_rules(path: Path | None = None) -> RuleSet:
    """Load rules from ``path``, or the packaged defaults when it is ``None``."""
    if path is None:
        text = resources.files("inbox_triage").joinpath("default_rules.toml").read_text("utf-8")
    else:
        try:
            text = path.read_text("utf-8-sig")  # Windows editors may add a BOM
        except UnicodeDecodeError as exc:
            raise RuleConfigError("the file is not UTF-8 text") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RuleConfigError(f"invalid TOML: {exc}") from exc
    return parse_rules(data)


def clamp_priority(value: int) -> int:
    """Keep a priority inside the 0..100 range."""
    return max(0, min(100, value))


class RuleClassifier:
    """Classify messages with a :class:`RuleSet`. Works fully offline."""

    def __init__(self, ruleset: RuleSet | None = None) -> None:
        self.ruleset = ruleset if ruleset is not None else load_rules()

    def classify(self, email: Email) -> Classification:
        """Score every category and return the winner with its reasons."""
        ruleset = self.ruleset
        matched = [rule for rule in ruleset.rules if rule.matches(email)]
        if not matched:
            category = ruleset.default_category
            reasons = [f"no rule matched; default category '{category}'"]
        else:
            scores: dict[str, int] = {}
            for rule in matched:
                scores[rule.category] = scores.get(rule.category, 0) + rule.weight
            order = ruleset.categories
            category = max(scores, key=lambda c: (scores[c], -order.index(c)))
            reasons = [f"{rule.name} (+{rule.weight} {rule.category})" for rule in matched]

        found = ruleset.override_for(email)
        if found and found.override.category:
            category = found.override.category
            reasons.append(found.reason(f"category '{category}'"))

        priority = ruleset.base_priority + ruleset.category_priority.get(category, 0)
        priority += sum(rule.priority for rule in matched if rule.category == category)
        return Classification(
            category=category,
            priority=clamp_priority(priority),
            reasons=reasons,
            source="rules",
            raw_priority=priority,
        )
