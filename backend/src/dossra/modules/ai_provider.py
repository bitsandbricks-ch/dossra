"""The AI services that can write answers. Both are Swiss and speak the OpenAI chat format, so one small client does.

To add a provider: add it to PROVIDERS (its base address ends before /chat/completions) and give it its German text in
web/src/pages/admin/AiPage.tsx.

Addresses and models checked on 2026-12-21: Infomaniak from the list at mastra.ai/models/providers/infomaniak and
developer.infomaniak.com, Proton from proton.me/support/lumo-api-get-started. Models change: System > KI-Antworten
reads the provider's current list with "Verbindung prüfen".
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
    base_url: str  # {product} is filled with the product number
    default_model: str
    needs_product: bool = False
    params: dict[str, Any] = field(default_factory=dict)  # sent with every request


PROVIDERS: dict[str, Provider] = {
    "infomaniak": Provider("Infomaniak", "https://api.infomaniak.com/2/ai/{product}/openai/v1",
                           "mistralai/Mistral-Small-4-119B-2603", needs_product=True, params={"temperature": 0}),
    "proton": Provider("Proton (Lumo)", "https://lumo-api.proton.me/v1", "lumo-lite"),
}
DEFAULT_PROVIDER = "infomaniak"


def http_client() -> httpx.Client:
    """One place to make the client, so tests can put a fake service behind it."""
    return httpx.Client(timeout=TIMEOUT)


def _request(method: str, provider: str, product: str, key: str, path: str, body: dict | None = None) -> dict:
    pr = PROVIDERS[provider]
    url = pr.base_url.format(product=product) + path
    try:
        with http_client() as client:
            r = client.request(method, url, json=body, headers={"Authorization": f"Bearer {key}"})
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
         max_tokens: int = MAX_TOKENS) -> str:
    """The text the model answers with. Raises AiError."""
    pr = PROVIDERS[provider]
    data = _request("POST", provider, product, key, "/chat/completions",
                    {"model": model, "messages": messages, "max_tokens": max_tokens, **pr.params})
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AiError(f"{pr.name} hat keine lesbare Antwort geschickt.") from exc
    if not isinstance(text, str) or not text.strip():
        raise AiError(f"{pr.name} hat eine leere Antwort geschickt.")
    return text


def models(provider: str, product: str, key: str) -> list[str]:
    """The provider's model names. Raises AiError."""
    rows = _request("GET", provider, product, key, "/models").get("data")
    return sorted({str(x["id"]) for x in rows if isinstance(x, dict) and x.get("id")}) if isinstance(rows, list) else []
