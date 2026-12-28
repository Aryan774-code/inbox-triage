"""Plain dataclasses shared by every stage of the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


@dataclass(frozen=True)
class Email:
    """A parsed message, reduced to the parts the triage steps need."""

    id: str
    source: str
    subject: str
    sender_name: str
    sender_address: str
    recipients: tuple[str, ...]
    date: datetime | None
    body: str
    headers: dict[str, str] = field(default_factory=dict)
    attachments: tuple[str, ...] = ()

    @property
    def sender(self) -> str:
        """Display form of the sender: ``Name <address>`` or just the address."""
        if self.sender_name and self.sender_address:
            return f"{self.sender_name} <{self.sender_address}>"
        return self.sender_address or self.sender_name or "(unknown sender)"


@dataclass
class Classification:
    """The outcome of a classifier for one message."""

    category: str
    priority: int
    reasons: list[str] = field(default_factory=list)
    source: str = "rules"


@dataclass(frozen=True)
class DateMention:
    """A date found in the message text, with the text that produced it."""

    text: str
    date: date


@dataclass
class TriageResult:
    """Everything the digest needs to know about one message."""

    email: Email
    classification: Classification
    action_items: list[str] = field(default_factory=list)
    dates: list[DateMention] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable view of the result."""
        email = self.email
        return {
            "id": email.id,
            "source": email.source,
            "subject": email.subject,
            "from": email.sender_address,
            "from_name": email.sender_name,
            "date": email.date.isoformat() if email.date else None,
            "category": self.classification.category,
            "priority": self.classification.priority,
            "classified_by": self.classification.source,
            "reasons": list(self.classification.reasons),
            "action_items": list(self.action_items),
            "dates": [{"text": d.text, "date": d.date.isoformat()} for d in self.dates],
            "attachments": list(email.attachments),
        }
