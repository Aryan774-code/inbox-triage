"""Group messages into conversations using their threading headers.

Only ``Message-ID``, ``In-Reply-To`` and ``References`` are used. Messages with
the same subject but no header link stay separate: guessing from subjects
merges unrelated mail ("Invoice", "Hello").
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from inbox_triage.models import Email

_BRACKETED_ID = re.compile(r"<([^<>\s]+)>")


@dataclass(frozen=True)
class Thread:
    """One conversation. ``members`` are indexes into the grouped sequence, oldest first."""

    id: str
    members: tuple[int, ...]


def _message_ids(value: str) -> list[str]:
    """Return the message ids in a header value, without angle brackets.

    A value without brackets is accepted only when it is a single token, so
    old free-text forms ("Your message of Monday") produce no id.
    """
    ids = _BRACKETED_ID.findall(value)
    if ids:
        return ids
    tokens = value.split()
    return tokens if len(tokens) == 1 and not set("<>") & set(tokens[0]) else []


def _own_id(email: Email) -> str | None:
    # ``Email.id`` falls back to the source path, which is not a message id.
    value = email.headers.get("message-id") or (email.id if email.id.startswith("<") else "")
    ids = _message_ids(value)
    return ids[0] if ids else None


def _referenced_ids(email: Email) -> list[str]:
    """Ids of earlier messages, oldest first."""
    ids: list[str] = []
    for header in ("references", "in-reply-to"):
        ids.extend(_message_ids(email.headers.get(header, "")))
    return ids


def group_threads(emails: Sequence[Email]) -> list[Thread]:
    """Split ``emails`` into threads, in order of each thread's first appearance.

    Two messages share a thread when a chain of ids connects them, including
    ids of messages that are not present. The links are treated as undirected,
    so input order, reference cycles and duplicate ids do not matter. A message
    with no usable ids forms a thread of its own.
    """
    parent: dict[str, str] = {}

    def find(node: str) -> str:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    nodes: list[str] = []
    for index, email in enumerate(emails):
        own = _own_id(email)
        # The two prefixes keep placeholder nodes and real ids apart.
        node = f"id:{own}" if own else f"index:{index}"
        nodes.append(node)
        for reference in _referenced_ids(email):
            parent[find(f"id:{reference}")] = find(node)

    groups: dict[str, list[int]] = {}
    for index, node in enumerate(nodes):
        groups.setdefault(find(node), []).append(index)

    threads: list[Thread] = []
    for members in groups.values():
        members.sort(key=lambda i: (emails[i].sent_timestamp, i))
        first = emails[members[0]]
        root = next(iter(_referenced_ids(first)), None) or _own_id(first)
        thread_id = f"<{root}>" if root else first.id
        threads.append(Thread(id=thread_id, members=tuple(members)))
    return threads
