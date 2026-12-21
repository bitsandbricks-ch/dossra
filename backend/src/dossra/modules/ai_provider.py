"""The AI services that can write answers: two Swiss ones for the office, OpenAI and Anthropic to compare them with.

All but Anthropic speak the OpenAI chat format, so one small client does. Anthropic has its own (``api="anthropic"``):
other headers, the system prompt as its own field, and the answer in blocks.

To add a provider: add it to PROVIDERS (its base address ends before /chat/completions) and give it its German text in
web/src/pages/admin/AiPage.tsx.

Addresses and models checked on 2026-12-21: Infomaniak from the list at mastra.ai/models/providers/infomaniak and
developer.infomaniak.com, Proton from proton.me/support/lumo-api-get-started, OpenAI from
developers.openai.com/api/docs/models, Anthropic from platform.claude.com/docs. Models change: System > KI-Antworten
reads the provider's current list with "Speichern und prüfen".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

TIMEOUT = httpx.Timeout(90, connect=10)
MAX_TOKENS = 4000


class AiError(Exception):
    """The AI service did not answer. German, shown to the person."""


@dataclass(frozen=True)
class Provider:
    name: str
    place: str  # where the text goes, shown with every answer
    base_url: str  # {product} is filled with the product number
    default_model: str
    needs_product: bool = False
    api: str = "openai"  # or "anthropic"
    params: dict[str, Any] = field(default_factory=dict)  # sent with every request
    limit: str = "max_tokens"  # what the provider calls the longest answer
    max_tokens: int = MAX_TOKENS  # more for models that think first, because that counts too
    suggested: tuple[str, ...] = ()  # models worth trying, offered first


PROVIDERS: dict[str, Provider] = {
    "infomaniak": Provider("Infomaniak", "Schweiz", "https://api.infomaniak.com/2/ai/{product}/openai/v1",
                           "mistralai/Mistral-Small-4-119B-2603", needs_product=True, params={"temperature": 0}),
    "proton": Provider("Proton (Lumo)", "Schweiz und EU", "https://lumo-api.proton.me/v1", "lumo-lite"),
    "openai": Provider("OpenAI (ChatGPT)", "USA", "https://api.openai.com/v1", "gpt-6.2-sol",
                       limit="max_completion_tokens", max_tokens=16000,
                       suggested=("gpt-6.2-sol", "gpt-6.3-astra", "gpt-6-luna")),
    "anthropic": Provider("Anthropic (Claude)", "USA", "https://api.anthropic.com/v1", "claude-sonnet-5-6",
                          api="anthropic", max_tokens=16000,
                          suggested=("claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5")),
}
DEFAULT_PROVIDER = "infomaniak"


def http_client() -> httpx.Client:
    """One place to make the client, so tests can put a fake service behind it."""
    return httpx.Client(timeout=TIMEOUT)


def _request(method: str, provider: str, product: str, key: str, path: str, body: dict | None = None) -> dict:
    pr = PROVIDERS[provider]
    url = pr.base_url.format(product=product) + path
    headers = ({"x-api-key": key, "anthropic-version": "2026-10-21"} if pr.api == "anthropic"
               else {"Authorization": f"Bearer {key}"})
    try:
        with http_client() as client:
            r = client.request(method, url, json=body, headers=headers)
    except httpx.TimeoutException as exc:
        raise AiError(f"{pr.name} hat zu lange nicht geantwortet. Versuch es nochmals.") from exc
    except httpx.HTTPError as exc:
        raise AiError(f"{pr.name} ist nicht erreichbar.") from exc
    if r.status_code in (401, 403):
        raise AiError(f"{pr.name} lehnt den API-Schlüssel ab.")
    if r.status_code == 402:
        raise AiError(f"{pr.name}: kein Guthaben.")
    if r.status_code == 404:
        raise AiError(f"{pr.name} kennt {'die Produktnummer oder ' if pr.needs_product else ''}das Modell nicht.")
    if r.status_code == 429:
        raise AiError(f"{pr.name}: zu viele Anfragen oder Guthaben aufgebraucht. Versuch es später nochmals.")
    if r.status_code != 200:
        raise AiError(f"{pr.name} antwortet mit HTTP {r.status_code}.")
    try:
        data = r.json()
    except ValueError as exc:
        raise AiError(f"{pr.name} hat keine lesbare Antwort geschickt.") from exc
    if not isinstance(data, dict):
        raise AiError(f"{pr.name} hat keine lesbare Antwort geschickt.")
    return data


def chat(provider: str, product: str, key: str, model: str, messages: list[dict[str, str]],
         max_tokens: int | None = None) -> str:
    """The text the model answers with. Raises AiError."""
    pr = PROVIDERS[provider]
    body: dict[str, Any] = {"model": model, "messages": messages, pr.limit: max_tokens or pr.max_tokens, **pr.params}
    try:
        if pr.api == "anthropic":
            body["messages"] = [m for m in messages if m["role"] != "system"]
            if system := "\n\n".join(m["content"] for m in messages if m["role"] == "system"):
                body["system"] = system
            data = _request("POST", provider, product, key, "/messages", body)
            if data.get("stop_reason") == "refusal":
                raise AiError(f"{pr.name} will diese Frage nicht beantworten.")
            text = "".join(b["text"] for b in data["content"] if b["type"] == "text")  # without its thinking
        else:
            text = _request("POST", provider, product, key, "/chat/completions", body)["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AiError(f"{pr.name} hat keine lesbare Antwort geschickt.") from exc
    if not isinstance(text, str) or not text.strip():
        raise AiError(f"{pr.name} hat eine leere Antwort geschickt.")
    return text


def models(provider: str, product: str, key: str) -> list[str]:
    """The provider's model names. Raises AiError."""
    rows = _request("GET", provider, product, key, "/models").get("data")
    return sorted({str(x["id"]) for x in rows if isinstance(x, dict) and x.get("id")}) if isinstance(rows, list) else []
