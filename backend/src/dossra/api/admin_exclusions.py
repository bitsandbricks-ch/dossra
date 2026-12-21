"""System › Ausschlüsse: list, add, change and remove search exclusion rules (modules/exclusions.py). Admins only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit
from ..core.auth import Principal
from ..modules import exclusions
from .deps import DB, admin

router = APIRouter(prefix="/api/admin/exclusions", tags=["admin"])


class RuleIn(BaseModel):
    kind: str
    pattern: str
    source: str | None = None
    words: list[str] = []
    enabled: bool = True


class RulePatch(BaseModel):
    kind: str | None = None
    pattern: str | None = None
    source: str | None = None
    words: list[str] | None = None
    enabled: bool | None = None


def _clean(data: dict) -> dict:
    try:
        return exclusions.clean_rule(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("")
def list_rules(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    return {"rules": exclusions.with_counts(s, exclusions.rules(s), list(p.nas_groups)),
            "kinds": exclusions.LABELS}


@router.post("/preview")
def preview(body: RuleIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """How many files a rule (not saved yet) would cover, with a few examples: for the dialog."""
    return exclusions.with_counts(s, [{"id": "", **_clean(body.model_dump())}], list(p.nas_groups))[0]


@router.post("", status_code=201)
def add_rule(body: RuleIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    _clean(body.model_dump())
    rule = exclusions.add(s, body.model_dump(), p.id)
    audit.record(s, p.id, "exclusion.create", rule["id"], kind=rule["kind"], pattern=rule["pattern"])
    return rule


@router.patch("/{rule_id}")
def change_rule(rule_id: str, body: RulePatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    data = body.model_dump(exclude_unset=True)
    current = next((r for r in exclusions.rules(s) if r["id"] == rule_id), None)
    if current is None:
        raise HTTPException(404, "Regel nicht gefunden.")
    _clean({**current, **data})
    rule = exclusions.update(s, rule_id, data, p.id)
    audit.record(s, p.id, "exclusion.update", rule_id, fields=",".join(data))
    return rule


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: str, s: Session = DB, p: Principal = Depends(admin)) -> None:
    if not exclusions.delete(s, rule_id, p.id):
        raise HTTPException(404, "Regel nicht gefunden.")
    audit.record(s, p.id, "exclusion.delete", rule_id)
