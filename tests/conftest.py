"""Shared fixtures. Every test runs offline."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import settings

from inbox_triage.models import Email

# Property tests: the "ci" profile always tries the same examples, so a run on
# GitHub can be repeated. Locally the examples change from run to run.
settings.register_profile("ci", derandomize=True, deadline=None, max_examples=200)
settings.register_profile("dev", deadline=None, max_examples=100)
settings.register_profile("thorough", deadline=None, max_examples=3000)  # a long local search
settings.load_profile(
    os.environ.get("HYPOTHESIS_PROFILE") or ("ci" if os.environ.get("CI") else "dev")
)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.fixture
def samples_dir() -> Path:
    return SAMPLES


@pytest.fixture(autouse=True)
def _no_real_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure no test can pick up a real API key or model override."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TRIAGE_MODEL", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)


def make_email(
    subject: str = "Hello",
    body: str = "Just saying hi.",
    sender: str = "sam@example.com",
    sender_name: str = "Sam",
    headers: dict[str, str] | None = None,
    attachments: tuple[str, ...] = (),
    date: datetime | None = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc),
) -> Email:
    """Build an :class:`Email` without going through the parser."""
    return Email(
        id=f"<{subject}@test>",
        source="test",
        subject=subject,
        sender_name=sender_name,
        sender_address=sender,
        recipients=("alex.rivera@example.com",),
        date=date,
        body=body,
        headers={k.lower(): v for k, v in (headers or {}).items()},
        attachments=attachments,
    )
