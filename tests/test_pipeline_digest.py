from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from inbox_triage.digest import build_digest, render_markdown, write_digest
from inbox_triage.models import Classification
from inbox_triage.parser import load_path
from inbox_triage.pipeline import triage, triage_email
from inbox_triage.rules import RuleClassifier, load_rules

from .conftest import make_email

RULESET = load_rules()


def test_samples_are_sorted_by_priority(samples_dir: Path) -> None:
    results = triage(load_path(samples_dir), RuleClassifier(RULESET), RULESET)
    priorities = [r.classification.priority for r in results]
    assert priorities == sorted(priorities, reverse=True)
    assert results[0].classification.category == "urgent"
    assert results[-1].classification.category == "spam-like"


def test_action_item_and_deadline_bonus_are_explained() -> None:
    email = make_email(
        subject="Review needed: budget",
        body="Could you review the budget by tomorrow? Please send comments to Dana.",
    )
    result = triage_email(email, RuleClassifier(RULESET), RULESET)
    # base 30 + action-needed 25 + 2 action items (10) + near deadline (10)
    assert result.classification.priority == 75
    assert "+10 priority: 2 action item(s)" in result.classification.reasons
    assert any("date within 2 day(s)" in r for r in result.classification.reasons)
    assert [d.date for d in result.dates] == [date(2026, 12, 29)]


def test_no_bonus_for_newsletters() -> None:
    email = make_email(
        subject="Weekly newsletter",
        body="Please read our update today. Unsubscribe here.",
        headers={"List-Unsubscribe": "<https://example.org/u>"},
    )
    result = triage_email(email, RuleClassifier(RULESET), RULESET)
    assert result.classification.category == "newsletter"
    assert result.classification.priority == 15


def test_llm_priority_is_left_untouched() -> None:
    class FixedClassifier:
        def classify(self, email):  # noqa: ANN001, ANN201
            return Classification("urgent", 50, ["llm (stub): fixed"], source="llm")

    email = make_email(body="Please reply today.")
    result = triage_email(email, FixedClassifier(), RULESET)
    assert result.classification.priority == 50
    assert result.action_items == ["Please reply today."]


def test_digest_json_and_markdown(samples_dir: Path, tmp_path: Path) -> None:
    results = triage(load_path(samples_dir), RuleClassifier(RULESET), RULESET)
    digest = build_digest(results, generated_on=date(2026, 12, 28), source="samples")

    assert digest["total"] == 7
    assert digest["counts"] == {
        "urgent": 1,
        "action-needed": 2,
        "invoice": 1,
        "personal": 1,
        "newsletter": 1,
        "spam-like": 1,
    }
    first = digest["messages"][0]
    assert first["category"] == "urgent"
    assert first["from"] == "priya.nair@ops.example.com"
    assert first["dates"] == [{"text": "today", "date": "2026-12-28"}]

    markdown = render_markdown(digest)
    assert markdown.startswith("# Inbox digest - 2026-12-28\n")
    assert "| action-needed | 2 |" in markdown
    assert "- [ ] Please pay by the due date to avoid a late fee." in markdown
    assert "### urgent (1)" in markdown
    assert markdown.index("### urgent") < markdown.index("### spam-like")

    md_path, json_path = tmp_path / "out" / "digest.md", tmp_path / "out" / "digest.json"
    write_digest(digest, md_path, json_path)
    assert md_path.read_text(encoding="utf-8") == markdown
    assert json.loads(json_path.read_text(encoding="utf-8")) == digest


def test_table_cells_escape_pipes() -> None:
    result = triage_email(make_email(subject="A | B"), RuleClassifier(RULESET), RULESET)
    markdown = render_markdown(build_digest([result], date(2026, 12, 28), "x"))
    assert "| A \\| B |" in markdown


def test_empty_digest() -> None:
    markdown = render_markdown(build_digest([], date(2026, 12, 28), "empty"))
    assert "No messages found." in markdown
