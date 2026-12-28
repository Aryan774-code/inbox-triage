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
from importlib import resources
from pathlib import Path
from typing import Any

from inbox_triage.models import Classification, Email

Predicate = Callable[[Email], bool]


class RuleConfigError(ValueError):
    """Raised when a rules file is malformed."""


def _as_list(key: str, value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return value
    raise RuleConfigError(f"'{key}' must be a non-empty string or list of strings")


def _phrase_pattern(terms: list[str]) -> re.Pattern[str]:
    """Match any term as a whole word or phrase, ignoring case."""
    return re.compile("|".join(rf"(?<!\w){re.escape(t)}(?!\w)" for t in terms), re.IGNORECASE)


def _regex(key: str, value: Any) -> re.Pattern[str]:
    if not isinstance(value, str):
        raise RuleConfigError(f"'{key}' must be a string")
    try:
        return re.compile(value, re.IGNORECASE)
    except re.error as exc:
        raise RuleConfigError(f"'{key}' is not a valid regular expression: {exc}") from exc


def _as_bool(key: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise RuleConfigError(f"'{key}' must be true or false")
    return value


def _is_all_caps(subject: str) -> bool:
    letters = [c for c in subject if c.isalpha()]
    return len(letters) >= 8 and all(c.isupper() for c in letters)


def _full_text(email: Email) -> str:
    return f"{email.subject}\n{email.body}"


def _build_predicate(key: str, value: Any) -> Predicate:
    """Turn one ``[rules.match]`` entry into a function of the email."""
    if key == "subject_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: bool(pattern.search(e.subject))
    if key == "body_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: bool(pattern.search(e.body))
    if key == "text_contains":
        pattern = _phrase_pattern(_as_list(key, value))
        return lambda e: bool(pattern.search(_full_text(e)))
    if key == "from_contains":
        needles = [v.lower() for v in _as_list(key, value)]
        return lambda e: any(n in f"{e.sender_name} {e.sender_address}".lower() for n in needles)
    if key == "from_domain":
        domains = [v.lower().lstrip("@") for v in _as_list(key, value)]

        def from_domain(e: Email) -> bool:
            domain = e.sender_address.rpartition("@")[2]
            return any(domain == d or domain.endswith("." + d) for d in domains)

        return from_domain
    if key == "has_header":
        names = [v.lower() for v in _as_list(key, value)]
        return lambda e: any(n in e.headers for n in names)
    if key == "subject_regex":
        pattern = _regex(key, value)
        return lambda e: bool(pattern.search(e.subject))
    if key == "text_regex":
        pattern = _regex(key, value)
        return lambda e: bool(pattern.search(_full_text(e)))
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

    @property
    def categories(self) -> tuple[str, ...]:
        """All categories this rule set can produce, in tie-break order."""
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


def parse_rules(data: dict[str, Any]) -> RuleSet:
    """Build a :class:`RuleSet` from decoded TOML data."""
    settings = data.get("settings", {})
    raw_rules = data.get("rules", [])
    if not isinstance(raw_rules, list):
        raise RuleConfigError("'rules' must be an array of tables ([[rules]])")

    rules: list[Rule] = []
    names: set[str] = set()
    for index, raw in enumerate(raw_rules, start=1):
        where = f"rule #{index}"
        name = raw.get("name")
        category = raw.get("category")
        if not isinstance(name, str) or not name:
            raise RuleConfigError(f"{where}: missing 'name'")
        where = f"rule '{name}'"
        if name in names:
            raise RuleConfigError(f"{where}: duplicate rule name")
        names.add(name)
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

    category_priority = data.get("category_priority", {})
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in category_priority.values()):
        raise RuleConfigError("[category_priority] values must be integers")

    return RuleSet(
        rules=tuple(rules),
        default_category=str(settings.get("default_category", "personal")),
        base_priority=_int(settings, "base_priority", 30, "[settings]"),
        category_order=tuple(settings.get("category_order", ())),
        category_priority=dict(category_priority),
        no_bonus_categories=frozenset(settings.get("no_bonus_categories", ())),
        action_item_bonus=_int(settings, "action_item_bonus", 5, "[settings]"),
        action_item_bonus_cap=_int(settings, "action_item_bonus_cap", 15, "[settings]"),
        deadline_bonus=_int(settings, "deadline_bonus", 10, "[settings]"),
        deadline_window_days=_int(settings, "deadline_window_days", 2, "[settings]"),
    )


def load_rules(path: Path | None = None) -> RuleSet:
    """Load rules from ``path``, or the packaged defaults when it is ``None``."""
    if path is None:
        text = resources.files("inbox_triage").joinpath("default_rules.toml").read_text("utf-8")
    else:
        text = path.read_text("utf-8")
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

        priority = ruleset.base_priority + ruleset.category_priority.get(category, 0)
        priority += sum(rule.priority for rule in matched if rule.category == category)
        return Classification(
            category=category,
            priority=clamp_priority(priority),
            reasons=reasons,
            source="rules",
        )
