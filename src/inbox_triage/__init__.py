"""inbox-triage: rule-based email triage with an optional LLM classifier."""

from inbox_triage.models import Classification, DateMention, Email, TriageResult

__all__ = ["Classification", "DateMention", "Email", "TriageResult", "__version__"]

__version__ = "0.1.0"
