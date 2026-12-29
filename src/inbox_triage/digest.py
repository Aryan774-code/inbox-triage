"""Build the digest and render it as Markdown and JSON (HTML is in ``html_digest``)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from inbox_triage.models import DateMention, Email, TriageResult
from inbox_triage.text import clean_inline
from inbox_triage.threads import group_threads

TOP_N = 5
# Version of the JSON digest. It changes only when a field is removed or
# changes meaning; new fields may appear without a new number.
SCHEMA_VERSION = 1


def build_digest(
    results: list[TriageResult],
    generated_on: date,
    source: str,
    skipped: Sequence[tuple[str, str]] = (),
    duplicates: Sequence[tuple[Email, Email]] = (),
    llm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the digest as a plain dictionary (the JSON output).

    ``results`` is expected to be sorted by priority; categories are listed in
    the order of their highest-priority message. Due dates are compared with
    ``generated_on``. ``skipped`` lists messages that could not be read, as
    ``(source, error)`` pairs. ``duplicates`` lists repeated copies that were
    left out, as ``(duplicate, kept)`` pairs. ``llm`` describes the LLM
    classifier of the run (model, address, token usage) when one was used.
    """
    counts: dict[str, int] = {}
    messages: list[dict[str, Any]] = []
    for result in results:
        category = result.classification.category
        counts[category] = counts.get(category, 0) + 1
        message = result.to_dict()
        message["due"] = [_due(mention, generated_on) for mention in result.due_dates]
        messages.append(message)

    threads: list[dict[str, Any]] = []
    for thread in group_threads([result.email for result in results]):
        members = [messages[i] for i in thread.members]
        for message in members:
            message["thread_id"] = thread.id
        sent = [m["date"] for m in members if m["date"]]
        threads.append(
            {
                "id": thread.id,
                "subject": members[0]["subject"],
                "count": len(members),
                "priority": max(m["priority"] for m in members),
                "first_date": sent[0] if sent else None,
                "last_date": sent[-1] if sent else None,
                "participants": list(dict.fromkeys(m["from"] or m["from_name"] for m in members)),
                # Positions in "messages": ids can be missing or duplicated.
                "messages": list(thread.members),
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_on": generated_on.isoformat(),
        "source": source,
        "total": len(results),
        "partial": bool(skipped),
        "counts": counts,
        "sections": _sections(messages, counts),
        "messages": messages,
        "threads": threads,
        "skipped": [{"source": name, "error": error} for name, error in skipped],
        "duplicates": [
            {"id": copy.id, "source": copy.source, "duplicate_of": kept.source}
            for copy, kept in duplicates
        ],
        "llm": llm,
    }


def _sections(messages: list[dict[str, Any]], counts: dict[str, int]) -> dict[str, Any]:
    """Return the sections of the Markdown digest as data.

    Every ``message`` value is a position in the top-level ``messages`` list.
    """
    positions = {id(message): index for index, message in enumerate(messages)}
    return {
        "summary": [{"category": name, "count": count} for name, count in counts.items()],
        "top_priorities": list(range(min(TOP_N, len(messages)))),
        "due_dates": [{**due, "message": positions[id(message)]} for due, message in due_items(messages)],
        "action_items": [
            {"text": item, "message": index}
            for index, message in enumerate(messages)
            for item in message["action_items"]
        ],
        "by_category": [
            {
                "category": name,
                "messages": [i for i, m in enumerate(messages) if m["category"] == name],
            }
            for name in counts
        ],
    }


def _due(mention: DateMention, today: date) -> dict[str, Any]:
    days = (mention.date - today).days
    status = "overdue" if days < 0 else "upcoming" if days else "today"
    return {"text": mention.text, "date": mention.date.isoformat(), "status": status, "days": days}


# --- helpers shared by the Markdown and HTML renderers -------------------------


def due_label(due: dict[str, Any]) -> str:
    """Describe a due date relative to the digest date."""
    if due["status"] == "today":
        return "due today"
    if due["status"] == "overdue":
        return f"overdue by {-due['days']} day(s)"
    return f"due in {due['days']} day(s)"


def due_items(messages: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return ``(due date, message)`` pairs, earliest date first."""
    pairs = [(due, message) for message in messages for due in message.get("due", [])]
    return sorted(pairs, key=lambda pair: pair[0]["date"])


def threads_with_messages(
    digest: dict[str, Any],
) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Return every thread of two or more messages with its messages, oldest first."""
    return [
        (thread, [digest["messages"][i] for i in thread["messages"]])
        for thread in digest.get("threads", [])
        if thread["count"] > 1
    ]


def thread_positions(digest: dict[str, Any]) -> dict[int, str]:
    """Map message positions to a label like ``2 of 3 in "Budget"``."""
    return {
        index: f"{place} of {thread['count']} in \"{thread['subject']}\""
        for thread in digest.get("threads", [])
        if thread["count"] > 1
        for place, index in enumerate(thread["messages"], start=1)
    }


def sent_label(message: dict[str, Any]) -> str:
    """Return the sent time to the minute, for lists."""
    return message["date"][:16].replace("T", " ") if message["date"] else "unknown date"


def sender_label(message: dict[str, Any]) -> str:
    """Return ``Name <address>``, or whichever part is known."""
    name, address = message["from_name"], message["from"]
    if name and address:
        return f"{name} <{address}>"
    return address or name or "(unknown sender)"


# --- Markdown --------------------------------------------------------------------

_MD_SPECIAL = re.compile(r"[\\`*_\[\]<>|~]|&(?=#?\w+;)")
_MD_HASHES = re.compile(r"(?<!\S)#(?=[#\s]|$)")  # heading markers, not "#212"
_MD_LIST_MARKER = re.compile(r"^(?:(?=[-+=])|(\d+)(?=[.)]))")
_PLAIN_ADDRESS = re.compile(r"[A-Za-z0-9.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*")


def _md(text: str) -> str:
    """Escape untrusted text so Markdown shows it literally, on one line."""
    escaped = _MD_SPECIAL.sub(r"\\\g<0>", clean_inline(str(text)))
    return _MD_HASHES.sub(r"\\#", escaped)


def _md_item(text: str) -> str:
    """Like :func:`_md`, for text at the start of a list item: "1. x" starts a list."""
    return _MD_LIST_MARKER.sub(lambda m: f"{m[1] or ''}\\", _md(text))


def _md_sender(message: dict[str, Any]) -> str:
    name, address = message["from_name"], message["from"]
    if name and _PLAIN_ADDRESS.fullmatch(address):
        return f"{_md(name)} <{address}>"  # cannot contain markup, so keep it readable
    return _md(sender_label(message))


def _md_code(text: str) -> str:
    cleaned = clean_inline(text)
    return _md(cleaned) if "`" in cleaned else f"`{cleaned}`"


def render_markdown(digest: dict[str, Any]) -> str:
    """Render a digest dictionary as a Markdown document."""
    messages: list[dict[str, Any]] = digest["messages"]
    lines = [
        f"# Inbox digest - {digest['generated_on']}",
        "",
        f"Source: {_md_code(digest['source'])} - {digest['total']} message(s)",
        "",
    ]
    if digest.get("skipped"):
        lines += ["## Skipped", ""]
        lines += [f"- {_md_item(s['source'])}: {_md(s['error'])}" for s in digest["skipped"]]
        lines.append("")
    if digest.get("duplicates"):
        lines += ["## Duplicates", "", "Repeated copies of a message, counted once:", ""]
        lines += [
            f"- {_md_item(d['source'])}: same message as {_md(d['duplicate_of'])}"
            for d in digest["duplicates"]
        ]
        lines.append("")
    if not messages:
        lines.append("No messages found.")
        return "\n".join(lines) + "\n"

    lines += ["## Summary", "", "| Category | Messages |", "| --- | ---: |"]
    lines += [f"| {_md(category)} | {count} |" for category, count in digest["counts"].items()]

    lines += ["", "## Top priorities", "", "| Priority | Category | From | Subject |", "| ---: | --- | --- | --- |"]
    for message in messages[:TOP_N]:
        lines.append(
            f"| {message['priority']} | {_md(message['category'])} "
            f"| {_md(message['from_name'] or message['from'])} | {_md(message['subject'])} |"
        )

    due = due_items(messages)
    if due:
        lines += ["", "## Due dates", ""]
        lines += [
            f"- {item['date']} ({due_label(item)}): {_md(message['subject'])} "
            f"_({_md(message['from_name'] or message['from'])})_"
            for item, message in due
        ]

    with_actions = [m for m in messages if m["action_items"]]
    if with_actions:
        lines += ["", "## Action items", ""]
        for message in with_actions:
            for item in message["action_items"]:
                lines.append(
                    f"- [ ] {_md(item)} _({_md(message['from_name'] or message['from'])}: "
                    f"{_md(message['subject'])})_"
                )

    threads = threads_with_messages(digest)
    if threads:
        lines += ["", "## Threads", ""]
        for thread, members in threads:
            lines.append(
                f"- {_md_item(thread['subject'])} - {thread['count']} messages, "
                f"highest priority {thread['priority']}"
            )
            lines += [
                f"  - {sent_label(m)} - {_md(m['from_name'] or m['from'] or '(unknown sender)')}: "
                f"{_md(m['subject'])} ({_md(m['category'])}, {m['priority']})"
                for m in members
            ]

    positions = thread_positions(digest)
    lines += ["", "## Messages by category"]
    for category in digest["counts"]:
        group = [(i, m) for i, m in enumerate(messages) if m["category"] == category]
        lines += ["", f"### {_md(category)} ({len(group)})"]
        for index, message in group:
            lines += [
                "",
                f"#### {_md(message['subject'])}",
                "",
                f"- From: {_md_sender(message)}",
                f"- Sent: {message['date'] or 'unknown'}",
                f"- Priority: {message['priority']} (classified by {message['classified_by']})",
                f"- Why: {'; '.join(_md(reason) for reason in message['reasons'])}",
            ]
            if index in positions:
                lines.append(f"- Thread: {_md(positions[index])}")
            if message.get("due"):
                dues = ", ".join(f"{d['date']} ({due_label(d)})" for d in message["due"])
                lines.append(f"- Due: {dues}")
            if message["dates"]:
                dates = ", ".join(f"{d['date']} (\"{_md(d['text'])}\")" for d in message["dates"])
                lines.append(f"- Dates mentioned: {dates}")
            if message["attachments"]:
                lines.append(f"- Attachments: {', '.join(_md(a) for a in message['attachments'])}")
            if message["action_items"]:
                lines.append("- Action items:")
                lines += [f"  - {_md_item(item)}" for item in message["action_items"]]
    return "\n".join(lines) + "\n"


def render_json(digest: dict[str, Any], ascii_only: bool = False) -> str:
    """Render a digest dictionary as JSON text that ends with a newline.

    ``ascii_only`` escapes every non-ASCII character, so the text can be
    written to a terminal or pipe whatever its encoding is.
    """
    return json.dumps(digest, indent=2, ensure_ascii=ascii_only) + "\n"


def write_digest(
    digest: dict[str, Any],
    markdown_path: Path | None,
    json_path: Path | None,
    html_path: Path | None = None,
) -> None:
    """Write the digest as Markdown, JSON and HTML, each where a path is given."""
    from inbox_triage.html_digest import render_html  # it imports helpers from this module

    outputs: list[tuple[Path, str]] = []
    if markdown_path is not None:
        outputs.append((markdown_path, render_markdown(digest)))
    if json_path is not None:
        outputs.append((json_path, render_json(digest)))
    if html_path is not None:
        outputs.append((html_path, render_html(digest)))
    for path, text in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        # "replace": file names on Linux can contain bytes that are not UTF-8.
        path.write_text(text, encoding="utf-8", errors="replace", newline="\n")
