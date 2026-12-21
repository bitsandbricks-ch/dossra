"""What is sent to each kind of AI service, and how its answer is read. No network: the service is a fake."""

from __future__ import annotations

import json

import httpx
import pytest

from dossra.modules import ai_provider

TALK = [{"role": "system", "content": "Regeln"}, {"role": "user", "content": "Frage"}]


@pytest.fixture
def service(monkeypatch):
    seen = {"reply": {}}

    def answer(request: httpx.Request) -> httpx.Response:
        seen["request"] = request
        seen["body"] = json.loads(request.content) if request.content else None
        return httpx.Response(200, json=seen["reply"])

    monkeypatch.setattr(ai_provider, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    return seen


def test_openai_format(service):
    service["reply"] = {"choices": [{"message": {"content": "OK"}}]}
    assert ai_provider.chat("openai", "", "k", "gpt-x", TALK) == "OK"
    assert str(service["request"].url) == "https://api.openai.com/v1/chat/completions"
    assert service["request"].headers["authorization"] == "Bearer k"
    assert service["body"] == {"model": "gpt-x", "messages": TALK, "max_completion_tokens": 16000}

    ai_provider.chat("infomaniak", "4711", "k", "m", TALK, max_tokens=5)
    assert "/ai/4711/" in str(service["request"].url)
    assert service["body"] == {"model": "m", "messages": TALK, "max_tokens": 5, "temperature": 0}


def test_anthropic_format(service):
    service["reply"] = {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""},
                                                               {"type": "text", "text": "O"}, {"type": "text", "text": "K"}]}
    assert ai_provider.chat("anthropic", "", "k", "claude-x", TALK) == "OK"
    assert str(service["request"].url) == "https://api.anthropic.com/v1/messages"
    assert service["request"].headers["x-api-key"] == "k" and "authorization" not in service["request"].headers
    assert service["request"].headers["anthropic-version"]
    assert service["body"] == {"model": "claude-x", "system": "Regeln", "messages": TALK[1:], "max_tokens": 16000}
    service["reply"] = {"data": [{"id": "b"}, {"id": "a"}]}
    assert ai_provider.models("anthropic", "", "k") == ["a", "b"]


@pytest.mark.parametrize(("reply", "text"), [
    ({"stop_reason": "refusal", "content": []}, "will diese Frage nicht"),
    ({"stop_reason": "max_tokens", "content": []}, "leere Antwort"),
    ({"error": "x"}, "keine lesbare Antwort"),
])
def test_anthropic_without_an_answer(service, reply, text):
    service["reply"] = reply
    with pytest.raises(ai_provider.AiError, match=text):
        ai_provider.chat("anthropic", "", "k", "claude-x", TALK)


def test_every_provider_starts_with_a_suggested_model():
    for p in ai_provider.PROVIDERS.values():
        assert not p.suggested or p.default_model == p.suggested[0]
