"""inbox-triage: rule-based email triage with an optional LLM classifier."""

from inbox_triage.api import triage_path
from inbox_triage.digest import SCHEMA_VERSION
from inbox_triage.models import Classification, DateMention, Email, TriageResult

__all__ = [
    "SCHEMA_VERSION",
    "Classification",
    "DateMention",
    "Email",
    "TriageResult",
    "__version__",
    "triage_path",
]

__version__ = "0.4.3"
