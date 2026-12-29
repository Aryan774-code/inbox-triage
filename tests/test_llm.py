"""Tests for the Anthropic adapter. A stub client stands in for the SDK, so
no network request is ever made."""

from __future__ import annotations

import json
import sys
import types
from types import SimpleNamespace
from typing import Any

import pytest

from inbox_triage.classifier import Classifier
from inbox_triage.llm import (
    DEFAULT_MODEL,
    MAX_BODY_CHARS,
    AnthropicClassifier,
    LLMConfigError,
    build_default_client,
    resolve_model,
)
from inbox_triage.rules import RuleClassifier

from .conftest import make_email

CATEGORIES = ("urgent", "action-needed", "personal")


def reply(payload: Any, stop_reason: str = "end_turn") -> SimpleNamespace:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


class StubMessages:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class StubClient:
    def __init__(self, *outcomes: Any) -> None:
        self.messages = StubMessages(list(outcomes))


def classifier_with(client: StubClient, **kwargs: Any) -> AnthropicClassifier:
    return AnthropicClassifier(CATEGORIES, fallback=RuleClassifier(), client=client, **kwargs)


def test_successful_classification() -> None:
    client = StubClient(reply({"category": "urgent", "priority": 91, "reason": "Production  outage."}))
    classifier = classifier_with(client)
    assert isinstance(classifier, Classifier)

    result = classifier.classify(make_email(subject="Site down", body="Everything is on fire."))

    assert (result.category, result.priority, result.source) == ("urgent", 91, "llm")
    assert result.reasons == [f"llm ({DEFAULT_MODEL}): Production outage."]
    assert (classifier.usage.calls, classifier.usage.input_tokens, classifier.usage.output_tokens) == (
        1,
        120,
        30,
    )


def test_request_shape() -> None:
    client = StubClient(reply({"category": "personal", "priority": 10, "reason": "chat"}))
    classifier_with(client).classify(make_email(subject="Lunch?", body="Tacos on Friday?"))

    (call,) = client.messages.calls
    assert call["model"] == DEFAULT_MODEL
    assert call["max_tokens"] > 0
    assert "untrusted" in call["system"]
    schema = call["output_config"]["format"]["schema"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert schema["properties"]["category"]["enum"] == list(CATEGORIES)
    assert schema["additionalProperties"] is False
    (message,) = call["messages"]
    assert message["role"] == "user"
    assert "Subject: Lunch?" in message["content"]
    assert "Tacos on Friday?" in message["content"]
    assert "thinking" not in call and "temperature" not in call


def test_model_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert resolve_model() == DEFAULT_MODEL == "claude-sonnet-5-6"
    monkeypatch.setenv("TRIAGE_MODEL", "some-other-model")
    client = StubClient(reply({"category": "personal", "priority": 5, "reason": "x"}))
    classifier = classifier_with(client)
    classifier.classify(make_email())
    assert client.messages.calls[0]["model"] == "some-other-model"
    assert classifier_with(StubClient(), model="explicit").model == "explicit"


def test_priority_is_clamped() -> None:
    client = StubClient(reply({"category": "urgent", "priority": 250, "reason": "x"}))
    assert classifier_with(client).classify(make_email()).priority == 100


@pytest.mark.parametrize(
    ("outcome", "why"),
    [
        (reply({"category": "made-up", "priority": 50, "reason": "x"}), "unknown category"),
        (reply({"category": "urgent", "priority": "high", "reason": "x"}), "priority is not a number"),
        (reply('{"category": "urgent", "priority": Infinity, "reason": "x"}'), "priority is not a number"),
        (SimpleNamespace(stop_reason="end_turn", content=None, usage=None), "no text block"),
        (reply("not json at all"), "invalid JSON"),
        (reply([1, 2]), "JSON is not an object"),
        (reply({"category": "urgent", "priority": 1, "reason": "x"}, "refusal"), "stop_reason=refusal"),
        (reply({"category": "urgent"}, "max_tokens"), "stop_reason=max_tokens"),
        (SimpleNamespace(stop_reason="end_turn", content=[], usage=None), "no text block"),
    ],
)
def test_unusable_response_falls_back_to_rules(outcome: Any, why: str) -> None:
    classifier = classifier_with(StubClient(outcome))
    result = classifier.classify(make_email(subject="Urgent: outage", body="Fix immediately."))
    assert result.source == "rules"
    assert result.category == "urgent"
    assert result.reasons[-1] == f"llm response unusable ({why}); used fallback classifier"


def test_api_error_falls_back_to_rules() -> None:
    classifier = classifier_with(StubClient(ConnectionError("boom")))
    result = classifier.classify(make_email())
    assert result.source == "rules"
    assert result.category == "personal"
    assert result.reasons[-1] == "llm call failed (ConnectionError); used fallback classifier"
    assert classifier.usage.calls == 0


def test_api_is_not_called_again_after_repeated_failures() -> None:
    client = StubClient(RuntimeError("a"), RuntimeError("b"))
    classifier = classifier_with(client, max_failures=2)
    for _ in range(4):
        result = classifier.classify(make_email())
    assert len(client.messages.calls) == 2
    assert result.reasons[-1] == "llm disabled after repeated failures; used fallback classifier"


def test_success_resets_the_failure_counter() -> None:
    ok = {"category": "personal", "priority": 20, "reason": "fine"}
    client = StubClient(RuntimeError("a"), reply(ok), RuntimeError("b"), reply(ok))
    classifier = classifier_with(client, max_failures=2)
    sources = [classifier.classify(make_email()).source for _ in range(4)]
    assert sources == ["rules", "llm", "rules", "llm"]


def test_long_body_is_cut_and_reported() -> None:
    client = StubClient(reply({"category": "personal", "priority": 20, "reason": "long"}))
    result = classifier_with(client).classify(make_email(body="x" * (MAX_BODY_CHARS + 500)))
    content = client.messages.calls[0]["messages"][0]["content"]
    assert "x" * (MAX_BODY_CHARS + 1) not in content
    assert "[Body cut to the first" in content
    assert result.reasons[-1] == f"body cut to {MAX_BODY_CHARS} characters before sending"


def test_missing_api_key_is_a_clear_error() -> None:
    with pytest.raises(LLMConfigError, match="ANTHROPIC_API_KEY is not set"):
        build_default_client()
    with pytest.raises(LLMConfigError):
        AnthropicClassifier(CATEGORIES, fallback=RuleClassifier())


def test_default_client_gets_the_key_explicitly(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fake ``anthropic`` module records how the client would be built."""
    created: list[dict[str, Any]] = []
    fake = types.ModuleType("anthropic")
    fake.Anthropic = lambda **kwargs: created.append(kwargs) or "fake-client"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-real-key")

    assert build_default_client() == "fake-client"
    assert created == [{"api_key": "placeholder-not-a-real-key"}]

    fake.DefaultHttpxClient = lambda **kwargs: ("http-client", kwargs)  # type: ignore[attr-defined]
    assert build_default_client("http://127.0.0.1:9") == "fake-client"
    assert created[1] == {
        "api_key": "placeholder-not-a-real-key",
        "base_url": "http://127.0.0.1:9",
        "http_client": ("http-client", {"follow_redirects": False}),
    }


def test_missing_sdk_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "anthropic", None)  # makes "import anthropic" fail
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-real-key")
    with pytest.raises(LLMConfigError, match=r"inbox-triage\[llm\]"):
        build_default_client()


def test_requires_categories() -> None:
    with pytest.raises(ValueError):
        AnthropicClassifier((), fallback=RuleClassifier(), client=StubClient())
