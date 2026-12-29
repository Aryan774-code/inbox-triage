"""Score the default rules against the labelled evaluation set.

    python evalset/score.py            # print the report
    python evalset/score.py --json     # the same numbers as JSON

The data is synthetic and was written alongside the tool, so the numbers show
how the rules behave on these messages, not on anyone's real mailbox.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

from inbox_triage.parser import load_eml
from inbox_triage.pipeline import triage_email
from inbox_triage.rules import RuleClassifier, load_rules

HERE = Path(__file__).resolve().parent
CATEGORIES = ("urgent", "action-needed", "invoice", "newsletter", "spam-like", "personal")


def read_labels(root: Path = HERE) -> list[dict[str, str]]:
    """Return one row for each message: ``file``, ``category`` and ``tags``."""
    with (root / "labels.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def predict(root: Path = HERE) -> list[tuple[dict[str, str], str, int]]:
    """Run the default rules on every message: ``(label row, category, priority)``."""
    ruleset = load_rules()
    classifier = RuleClassifier(ruleset)
    rows = []
    for row in read_labels(root):
        email = load_eml(root / "messages" / row["file"])
        result = triage_email(email, classifier, ruleset).classification
        rows.append((row, result.category, result.priority))
    return rows


def score(root: Path = HERE) -> dict[str, Any]:
    """Return accuracy, per-category precision and recall, and the confusion table."""
    predictions = predict(root)
    confusion = {expected: dict.fromkeys(CATEGORIES, 0) for expected in CATEGORIES}
    tags: dict[str, list[int]] = {}
    wrong = []
    for row, category, _ in predictions:
        confusion[row["category"]][category] += 1
        correct = category == row["category"]
        if not correct:
            wrong.append({"file": row["file"], "expected": row["category"], "got": category})
        for tag in row["tags"].split():
            hits = tags.setdefault(tag, [0, 0])
            hits[0] += correct
            hits[1] += 1
    per_category = {}
    for name in CATEGORIES:
        true_positive = confusion[name][name]
        labelled = sum(confusion[name].values())
        predicted = sum(confusion[other][name] for other in CATEGORIES)
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / labelled if labelled else 0.0
        both = precision + recall
        per_category[name] = {
            "labelled": labelled,
            "predicted": predicted,
            "correct": true_positive,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / both, 3) if both else 0.0,
        }
    total = len(predictions)
    correct_total = sum(confusion[name][name] for name in CATEGORIES)
    return {
        "total": total,
        "correct": correct_total,
        "accuracy": round(correct_total / total, 3) if total else 0.0,
        "per_category": per_category,
        "confusion": confusion,
        "hard_cases": {tag: {"correct": c, "total": n} for tag, (c, n) in sorted(tags.items())},
        "wrong": wrong,
    }


def render(result: dict[str, Any]) -> str:
    """Return the report as Markdown, the form used in ``docs/evaluation.md``."""
    lines = [
        f"Messages: {result['total']}. Correct category: {result['correct']} "
        f"({result['accuracy']:.1%}).",
        "",
        "| Category | Labelled | Predicted | Correct | Precision | Recall | F1 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, row in result["per_category"].items():
        lines.append(
            f"| {name} | {row['labelled']} | {row['predicted']} | {row['correct']} "
            f"| {row['precision']:.2f} | {row['recall']:.2f} | {row['f1']:.2f} |"
        )
    lines += [
        "",
        "Confusion table (rows: the label; columns: what the tool said):",
        "",
        "| Label | " + " | ".join(CATEGORIES) + " |",
        "| --- |" + " ---: |" * len(CATEGORIES),
    ]
    for name in CATEGORIES:
        cells = " | ".join(str(result["confusion"][name][other]) for other in CATEGORIES)
        lines.append(f"| {name} | {cells} |")
    lines += ["", "Hard cases, by the tag in `labels.csv`:", "", "| Tag | Correct | Messages |",
              "| --- | ---: | ---: |"]
    for tag, hits in result["hard_cases"].items():
        lines.append(f"| {tag} | {hits['correct']} | {hits['total']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    result = score()
    if "--json" in args:
        print(json.dumps(result, indent=2))
    else:
        sys.stdout.write(render(result))
        if "--wrong" in args:
            for miss in result["wrong"]:
                print(f"{miss['file']}: expected {miss['expected']}, got {miss['got']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
