"""System › KI-Antworten: which AI answers, with which key, and what it may read (boards "Idee 23b").

Stored as one JSON value in ``app_setting`` under the key "ai". API keys are sealed (core/crypto.py) and never leave
the server again: the page only learns that a key is there. Off until an admin has entered a key and switched it on.

What the AI may read (``reads``): the office's files, laws (Bund, EU) and VKF rules each have a switch. Paid standards
(SIA, SN, EN, ISO, DIN, VSS) have none: they stay locked until the SIA agrees in writing (docs/ai-answers.md).
"""

from __future__ import annotations

import base64
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..core import crypto
from ..core.config import get_settings as app_settings
from ..core.models import AppSetting
from . import features
from .ai_provider import DEFAULT_PROVIDER, PROVIDERS

KEY = "ai"
READS = {"files": True, "laws": True, "vkf": False}


def _stored(s: Session) -> dict[str, Any]:
    row = s.get(AppSetting, KEY)
    return dict(row.value or {}) if row else {}


def get(s: Session) -> dict[str, Any]:
    v = _stored(s)
    provider = v.get("provider") if v.get("provider") in PROVIDERS else DEFAULT_PROVIDER
    return {
        "enabled": bool(v.get("enabled", False)),
        "provider": provider,
        "product_id": str(v.get("product_id") or ""),
        "models": {k: (v.get("models") or {}).get(k) or p.default_model for k, p in PROVIDERS.items()},
        "has_key": {k: bool((v.get("keys") or {}).get(k)) for k in PROVIDERS},
        "reads": {k: bool((v.get("reads") or {}).get(k, on)) for k, on in READS.items()},
    }


def api_key(s: Session, provider: str) -> str | None:
    blob = (_stored(s).get("keys") or {}).get(provider)
    return crypto.open_sealed(base64.b64decode(blob), f"ai:{provider}").get("key") if blob else None


def problem(st: dict[str, Any]) -> str | None:
    """What is missing before the chosen AI can answer. German, or None."""
    pr = PROVIDERS[st["provider"]]
    if not st["has_key"][st["provider"]]:
        return f"Für {pr.name} fehlt der API-Schlüssel."
    if pr.needs_product and not st["product_id"]:
        return f"Für {pr.name} fehlt die Produktnummer."
    return None


def save(s: Session, data: dict[str, Any], actor_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Change some values. ``api_key``: a new key for the chosen provider, "" removes it. Raises ValueError (German)."""
    v = _stored(s)
    if (provider := data.get("provider")) is not None:
        if provider not in PROVIDERS:
            raise ValueError("Unbekannter Anbieter.")
        v["provider"] = provider
    current = v.get("provider") or DEFAULT_PROVIDER
    if (product := data.get("product_id")) is not None:
        product = product.strip()
        if product and not (product.isascii() and product.isdigit()):  # it becomes part of the address
            raise ValueError("Die Produktnummer besteht nur aus Ziffern.")
        v["product_id"] = product
    if (model := data.get("model")) is not None:
        v["models"] = {**(v.get("models") or {}), current: model.strip()}
    if (key := data.get("api_key")) is not None:
        keys = {**(v.get("keys") or {})}
        if key.strip():
            if not key.strip().isascii() or any(c.isspace() for c in key.strip()):  # it becomes a header
                raise ValueError("Der API-Schlüssel enthält ungültige Zeichen.")
            keys[current] = base64.b64encode(crypto.seal({"key": key.strip()}, f"ai:{current}")).decode()
        else:
            keys.pop(current, None)
        v["keys"] = keys
    if (reads := data.get("reads")) is not None:
        if unknown := set(reads) - set(READS):
            raise ValueError("Gesperrt oder unbekannt: " + ", ".join(sorted(unknown)))
        v["reads"] = {**(v.get("reads") or {}), **{k: bool(on) for k, on in reads.items()}}
    if data.get("enabled") is not None:
        v["enabled"] = bool(data["enabled"])
    row = s.get(AppSetting, KEY)
    if row is None:
        row = AppSetting(key=KEY, value={})
        s.add(row)
    row.value = v
    row.updated_by = actor_id
    s.flush()
    st = get(s)
    if st["enabled"] and (missing := problem(st)):
        if data.get("enabled"):
            raise ValueError(missing)  # the request is rolled back
        v = {**v, "enabled": False}  # the key was removed, or a provider without a key chosen
        row.value = v
        s.flush()
        st = get(s)
    return st


def available(s: Session) -> bool:
    """Can people ask the AI? Switched on with a key, "Fragen (KI)" on in System › Funktionen, internet allowed."""
    st = get(s)
    return st["enabled"] and problem(st) is None and app_settings().outbound_enabled and features.area_on(s, "questions")
