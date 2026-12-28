"""Render the digest as one self-contained HTML page.

Everything that comes from an email is attacker-controlled, so every value goes
through :func:`_text`. The page has no scripts, no external resources and no
links built from message content; a Content-Security-Policy enforces the same.
"""

from __future__ import annotations

import html
from typing import Any

from inbox_triage.digest import (
    TOP_N,
    due_items,
    due_label,
    sender_label,
    sent_label,
    thread_positions,
    threads_with_messages,
)
from inbox_triage.text import clean_inline

_STYLE = """
:root { color-scheme: light dark; }
body { font: 16px/1.5 system-ui, sans-serif; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; vertical-align: top; padding: .35rem .6rem; border-bottom: 1px solid #8886; }
td.n, th.n { text-align: right; }
td, li, h3, h4, dd { overflow-wrap: anywhere; }
article { border: 1px solid #8886; border-radius: 6px; padding: .25rem 1rem 1rem; margin: 1rem 0; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; margin: 0; }
dt { font-weight: 600; }
dd { margin: 0; }
dd ul { margin: 0; padding-left: 1.2rem; }
.overdue { font-weight: 700; }
""".strip()

_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"


def _text(value: object) -> str:
    """Escape ``value`` for use as HTML text or a quoted attribute."""
    return html.escape(clean_inline(str(value)), quote=True)


def _isolated(value: object) -> str:
    """Escaped text whose direction cannot affect the text around it."""
    return f"<bdi>{_text(value)}</bdi>"


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def _message(message: dict[str, Any], index: int, position: str | None) -> list[str]:
    rows = [
        ("From", _isolated(sender_label(message))),
        ("Sent", _text(message["date"] or "unknown")),
        ("Priority", _text(f"{message['priority']} (classified by {message['classified_by']})")),
        ("Why", _list([_isolated(reason) for reason in message["reasons"]])),
    ]
    if position:
        rows.append(("Thread", _isolated(position)))
    if message.get("due"):
        rows.append(("Due", _list([_text(f"{d['date']} ({due_label(d)})") for d in message["due"]])))
    if message["dates"]:
        dates = [f'{_text(d["date"])} ("{_isolated(d["text"])}")' for d in message["dates"]]
        rows.append(("Dates mentioned", _list(dates)))
    if message["attachments"]:
        rows.append(("Attachments", _list([_isolated(name) for name in message["attachments"]])))
    if message["action_items"]:
        rows.append(("Action items", _list([_isolated(item) for item in message["action_items"]])))
    return [
        f'<article id="m{index}">',
        f"<h4>{_isolated(message['subject'])}</h4>",
        "<dl>",
        *(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in rows),
        "</dl>",
        "</article>",
    ]


def render_html(digest: dict[str, Any]) -> str:
    """Render a digest dictionary as a complete HTML document."""
    messages: list[dict[str, Any]] = digest["messages"]
    title = f"Inbox digest - {_text(digest['generated_on'])}"
    lines = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{title}</title>",
        f"<style>\n{_STYLE}\n</style>",
        "</head>",
        "<body>",
        f"<h1>{title}</h1>",
        f"<p>Source: <code>{_text(digest['source'])}</code> - {digest['total']} message(s)</p>",
    ]
    if digest.get("skipped"):
        lines.append("<h2>Skipped</h2>")
        lines.append(
            _list([f"{_isolated(s['source'])}: {_isolated(s['error'])}" for s in digest["skipped"]])
        )
    if digest.get("duplicates"):
        lines.append("<h2>Duplicates</h2>")
        lines.append("<p>Repeated copies of a message, counted once:</p>")
        lines.append(
            _list(
                [
                    f"{_isolated(d['source'])}: same message as {_isolated(d['duplicate_of'])}"
                    for d in digest["duplicates"]
                ]
            )
        )
    if not messages:
        lines += ["<p>No messages found.</p>", "</body>", "</html>"]
        return "\n".join(lines) + "\n"

    lines += [
        "<h2>Summary</h2>",
        '<table><thead><tr><th>Category</th><th class="n">Messages</th></tr></thead><tbody>',
        *(
            f'<tr><td>{_isolated(category)}</td><td class="n">{count}</td></tr>'
            for category, count in digest["counts"].items()
        ),
        "</tbody></table>",
        "<h2>Top priorities</h2>",
        '<table><thead><tr><th class="n">Priority</th><th>Category</th><th>From</th>'
        "<th>Subject</th></tr></thead><tbody>",
    ]
    for index, message in enumerate(messages[:TOP_N]):
        lines.append(
            f'<tr><td class="n">{message["priority"]}</td><td>{_isolated(message["category"])}</td>'
            f"<td>{_isolated(sender_label(message))}</td>"
            f'<td><a href="#m{index}">{_isolated(message["subject"])}</a></td></tr>'
        )
    lines.append("</tbody></table>")

    due = due_items(messages)
    if due:
        lines.append("<h2>Due dates</h2>")
        lines.append(
            _list(
                [
                    f'<span class="{_text(item["status"])}">{_text(item["date"])} '
                    f"({_text(due_label(item))})</span>: {_isolated(message['subject'])} "
                    f"- {_isolated(sender_label(message))}"
                    for item, message in due
                ]
            )
        )

    actions = [
        f"{_isolated(item)} <em>({_isolated(sender_label(m))}: {_isolated(m['subject'])})</em>"
        for m in messages
        for item in m["action_items"]
    ]
    if actions:
        lines += ["<h2>Action items</h2>", _list(actions)]

    threads = threads_with_messages(digest)
    if threads:
        lines.append("<h2>Threads</h2>")
        for thread, members in threads:
            lines.append(
                f"<h3>{_isolated(thread['subject'])}</h3>"
                f"<p>{thread['count']} messages, highest priority {thread['priority']}</p>"
            )
            lines.append(
                _list(
                    [
                        f"{_text(sent_label(m))} - {_isolated(sender_label(m))}: "
                        f"{_isolated(m['subject'])} ({_isolated(m['category'])}, {m['priority']})"
                        for m in members
                    ]
                )
            )

    positions = thread_positions(digest)
    lines.append("<h2>Messages by category</h2>")
    for category, count in digest["counts"].items():
        lines.append(f"<h3>{_isolated(category)} ({count})</h3>")
        for index, message in enumerate(messages):
            if message["category"] == category:
                lines += _message(message, index, positions.get(index))
    lines += ["</body>", "</html>"]
    return "\n".join(lines) + "\n"
