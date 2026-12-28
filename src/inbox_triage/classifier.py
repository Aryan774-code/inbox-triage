"""The ``Classifier`` protocol every classification backend implements."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from inbox_triage.models import Classification, Email


@runtime_checkable
class Classifier(Protocol):
    """Anything that can turn an :class:`Email` into a :class:`Classification`.

    The default implementation is
    :class:`inbox_triage.rules.RuleClassifier` (offline, deterministic).
    :class:`inbox_triage.llm.AnthropicClassifier` is an optional alternative.
    """

    def classify(self, email: Email) -> Classification:
        """Return the category, priority and reasons for ``email``."""
        ...
