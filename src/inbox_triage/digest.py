"""Build the digest and render it as Markdown and JSON."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from inbox_triage.models import TriageResult

TOP_N = 5


def build_digest(results: list[TriageResult], generated_on: date, source: str) -> dict[str, Any]:
    """Return the digest as a plain dictionary (the JSON output).

    ``results`` is expected to be sorted by priority; categories are listed in
    the order of their highest-priority message.
    """
    counts: dict[str, int] = {}
    for result in results:
        category = result.classification.category
        counts[category] = counts.get(category, 0) + 1
    return {
        "generated_on": generated_on.isoformat(),
        "source": source,
        "total": len(results),
        "counts": counts,
        "messages": [result.to_dict() for result in results],
    }


def _cell(text: str) -> str:
    """Make ``text`` safe inside a Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


def _sender(message: dict[str, Any]) -> str:
    name, address = message["from_name"], message["from"]
    if name and address:
        return f"{name} <{address}>"
    return address or name or "(unknown sender)"


def render_markdown(digest: dict[str, Any]) -> str:
    """Render a digest dictionary as a Markdown document."""
    messages: list[dict[str, Any]] = digest["messages"]
    lines = [
        f"# Inbox digest - {digest['generated_on']}",
        "",
        f"Source: `{digest['source']}` - {digest['total']} message(s)",
        "",
    ]
    if not messages:
        lines.append("No messages found.")
        return "\n".join(lines) + "\n"

    lines += ["## Summary", "", "| Category | Messages |", "| --- | ---: |"]
    lines += [f"| {_cell(category)} | {count} |" for category, count in digest["counts"].items()]

    lines += ["", "## Top priorities", "", "| Priority | Category | From | Subject |", "| ---: | --- | --- | --- |"]
    for message in messages[:TOP_N]:
        lines.append(
            f"| {message['priority']} | {_cell(message['category'])} "
            f"| {_cell(message['from_name'] or message['from'])} | {_cell(message['subject'])} |"
        )

    with_actions = [m for m in messages if m["action_items"]]
    if with_actions:
        lines += ["", "## Action items", ""]
        for message in with_actions:
            for item in message["action_items"]:
                lines.append(
                    f"- [ ] {item} _({message['from_name'] or message['from']}: "
                    f"{message['subject']})_"
                )

    lines += ["", "## Messages by category"]
    for category in digest["counts"]:
        group = [m for m in messages if m["category"] == category]
        lines += ["", f"### {category} ({len(group)})"]
        for message in group:
            lines += [
                "",
                f"#### {message['subject']}",
                "",
                f"- From: {_sender(message)}",
                f"- Sent: {message['date'] or 'unknown'}",
                f"- Priority: {message['priority']} (classified by {message['classified_by']})",
                f"- Why: {'; '.join(message['reasons'])}",
            ]
            if message["dates"]:
                dates = ", ".join(f"{d['date']} (\"{d['text']}\")" for d in message["dates"])
                lines.append(f"- Dates mentioned: {dates}")
            if message["attachments"]:
                lines.append(f"- Attachments: {', '.join(message['attachments'])}")
            if message["action_items"]:
                lines.append("- Action items:")
                lines += [f"  - {item}" for item in message["action_items"]]
    return "\n".join(lines) + "\n"


def write_digest(
    digest: dict[str, Any], markdown_path: Path, json_path: Path | None
) -> None:
    """Write the Markdown digest and, unless ``json_path`` is ``None``, the JSON."""
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(digest), encoding="utf-8", newline="\n")
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(digest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
