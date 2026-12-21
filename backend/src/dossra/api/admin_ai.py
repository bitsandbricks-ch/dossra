"""System › KI-Antworten: provider, key and what the AI may read (modules/ai_settings.py). Admins only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import audit
from ..core.auth import Principal
from ..core.config import get_settings
from ..modules import ai_provider, ai_settings, features
from .deps import DB, admin

router = APIRouter(prefix="/api/admin/ai", tags=["admin"])


class AiIn(BaseModel):
    """Only the given values change. ``api_key`` and ``model`` belong to the chosen provider; "" removes the key."""

    enabled: bool | None = None
    provider: str | None = None
    product_id: str | None = Field(None, max_length=20)
    model: str | None = Field(None, max_length=200)
    api_key: str | None = Field(None, max_length=500)
    reads: dict[str, bool] | None = None


def _state(s: Session) -> dict:
    st = ai_settings.get(s)
    return {**st, "needs_product": {k: p.needs_product for k, p in ai_provider.PROVIDERS.items()},
            "suggested": {k: list(p.suggested) for k, p in ai_provider.PROVIDERS.items()},
            # Why nobody can ask although it is switched on.
            "outbound": get_settings().outbound_enabled, "area_on": features.area_on(s, "questions")}


@router.get("")
def read(s: Session = DB, _p: Principal = Depends(admin)) -> dict:
    return _state(s)


@router.put("")
def change(body: AiIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    data = body.model_dump(exclude_unset=True)
    try:
        ai_settings.save(s, data, p.id)
    except ValueError as exc:
        s.rollback()
        raise HTTPException(422, str(exc)) from exc
    # The names of what changed, and the values that matter later; never the key.
    audit.record(s, p.id, "ai.settings", fields=",".join(sorted(data)),
                 **{k: data[k] for k in ("enabled", "provider", "reads") if k in data})
    return _state(s)


@router.post("/test")
def test(s: Session = DB, _p: Principal = Depends(admin)) -> dict:
    """Ask the chosen AI for one word (no office data), and read which models it offers."""
    st = ai_settings.get(s)
    if missing := ai_settings.problem(st):
        return {"ok": False, "detail": missing, "models": []}
    if not get_settings().outbound_enabled:
        return {"ok": False, "detail": "Verbindungen ins Internet sind auf diesem Server ausgeschaltet.", "models": []}
    provider, key = st["provider"], ai_settings.api_key(s, st["provider"]) or ""
    try:
        names = ai_provider.models(provider, st["product_id"], key)
    except ai_provider.AiError:
        names = []  # not every provider lists its models; the question below decides
    try:
        ai_provider.chat(provider, st["product_id"], key, st["models"][provider],
                         [{"role": "user", "content": "Antworte nur mit dem Wort OK."}], max_tokens=2000)
    except ai_provider.AiError as exc:
        return {"ok": False, "detail": str(exc), "models": names}
    return {"ok": True, "detail": st["models"][provider], "models": names}
