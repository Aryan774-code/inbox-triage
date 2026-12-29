"""A local stand-in for the Anthropic Messages API, for tests.

It listens on 127.0.0.1 only, answers ``POST /v1/messages`` in the Messages
response shape and records what it was sent. No test talks to a real service.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class StubApi:
    """One running stub server and the requests it has received."""

    def __init__(self, status: int = 200, redirect_to: str | None = None) -> None:
        self.status = status
        self.redirect_to = redirect_to
        self.requests: list[dict[str, Any]] = []
        self.verdict: dict[str, Any] = {"category": "urgent", "priority": 91, "reason": "stub says so"}
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # keep test output clean
                pass

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                stub.requests.append(
                    {
                        "path": self.path,
                        "headers": {name.lower(): value for name, value in self.headers.items()},
                        "body": json.loads(raw) if raw else None,
                    }
                )
                if stub.redirect_to is not None:
                    self.send_response(307)
                    self.send_header("Location", stub.redirect_to)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if stub.status != 200:
                    payload: dict[str, Any] = {
                        "type": "error",
                        "error": {"type": "authentication_error", "message": "invalid x-api-key"},
                    }
                else:
                    payload = {
                        "id": "msg_stub_0001",
                        "type": "message",
                        "role": "assistant",
                        "model": (json.loads(raw) or {}).get("model", "stub"),
                        "content": [{"type": "text", "text": json.dumps(stub.verdict)}],
                        "stop_reason": "end_turn",
                        "stop_sequence": None,
                        "usage": {"input_tokens": 120, "output_tokens": 30},
                    }
                data = json.dumps(payload).encode("utf-8")
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def keys_received(self) -> set[str]:
        """Every credential a request carried, whichever header the SDK used."""
        found: set[str] = set()
        for request in self.requests:
            headers = request["headers"]
            if "x-api-key" in headers:
                found.add(headers["x-api-key"])
            if headers.get("authorization", "").startswith("Bearer "):
                found.add(headers["authorization"].removeprefix("Bearer "))
        return found

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


@contextmanager
def stub_api(**options: Any) -> Iterator[StubApi]:
    stub = StubApi(**options)
    try:
        yield stub
    finally:
        stub.close()
