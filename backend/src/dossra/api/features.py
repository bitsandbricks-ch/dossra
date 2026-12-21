"""System › Funktionen and the setup step: read and change the content and area switches (modules/features.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit
from ..core.auth import Principal
from ..modules import features
from .deps import DB, admin

router = APIRouter(prefix="/api/admin/features", tags=["admin"])


class FeaturesIn(BaseModel):
    preset: str | None = None
    content: dict[str, bool] | None = None
    areas: dict[str, bool] | None = None


@router.get("")
def get_features(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    return {**features.get(s), "presets": features.presets()}


@router.put("")
def put_features(body: FeaturesIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    try:
        out = features.save(s, preset=body.preset, content=body.content, areas=body.areas, actor_id=p.id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit.record(s, p.id, "features.update", out["preset"], content=out["content"], areas=out["areas"],
                 reread=out["reread"])
    return {**out, "presets": features.presets()}
