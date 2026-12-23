"""Privat mode (DOSSRA_MODE=privat): the Start page and the Steuern and Fristen pages. docs/privat.md.

In the office mode every call here answers 404, so the office app has none of it.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import geodata
from ..core import audit
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import DEADLINE_KINDS, Deadline, TaxItem
from ..modules import files, home, zuhause
from .deps import DB, principal
from .files import _read


def privat_mode() -> None:
    if get_settings().mode != "privat":
        raise HTTPException(404, "Nur im Privat-Modus.")


router = APIRouter(prefix="/api/home", tags=["privat"], dependencies=[Depends(privat_mode)])


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


@router.get("/start")
def start(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Everything on the Start page except "Mein Zuhause" (that one asks geo.admin.ch and loads on its own)."""
    t = today()
    return {
        "today": t.isoformat(),
        "tax": home.tax_folder(s, p, t),
        "bills": home.bills(s, p, limit=3),
        "deadlines": [home.deadline_dict(x, t) for x in home.next_per_kind(home.deadlines(s, t))],
        "photos": home.on_this_day(s, p, t),
        "cleanup": home.cleanup(s, p),
    }


@router.get("/zuhause")
def mein_zuhause(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    st = get_settings()
    if not st.home_address:
        return {"address": None, "found": False, "facts": [], "note": "Keine Adresse eingetragen (DOSSRA_HOME_ADDRESS)."}
    if not st.outbound_enabled:
        return {"address": st.home_address, "found": False, "facts": [], "note": "Externe Abfragen sind ausgeschaltet."}
    try:
        return {**zuhause.home_facts(st.home_address, enabled=geodata.checker(s)), "note": None}
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"geo.admin.ch nicht erreichbar ({type(exc).__name__}).") from exc


# --- Steuern --------------------------------------------------------------------------------------------------------

@router.get("/steuern")
def steuern(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return home.tax_folder(s, p, today())


@router.get("/steuern/zip")
def steuern_zip(s: Session = DB, p: Principal = Depends(principal)) -> Response:
    """Every document the Steuerordner found, as one ZIP. Only files the viewer may see; written to the audit trail."""
    name, data = home.tax_zip(s, p, today(), lambda d: _read(s, d, files.DOWNLOAD_MAX_MB))
    audit.record(s, p.id, "home.tax_zip", name)
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


class TaxItemIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    detail: str | None = Field(None, max_length=200)
    query: str = Field(min_length=1, max_length=500)
    expected: int = Field(1, ge=1, le=20)


@router.put("/steuern/items/{item_id}")
def update_tax_item(item_id: uuid.UUID, body: TaxItemIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = s.get(TaxItem, item_id)
    if x is None:
        raise HTTPException(404, "Nicht gefunden.")
    x.label, x.detail, x.query, x.expected = body.label.strip(), (body.detail or "").strip() or None, body.query, body.expected
    s.flush()
    return home.tax_folder(s, p, today())


# --- Rechnungen -----------------------------------------------------------------------------------------------------

@router.get("/rechnungen")
def rechnungen(s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    return home.bills(s, p)


class PaidIn(BaseModel):
    paid: bool


@router.put("/rechnungen/{doc_id}")
def set_paid(doc_id: uuid.UUID, body: PaidIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    if not home.mark_paid(s, p, doc_id, body.paid, today()):
        raise HTTPException(404, "Nicht gefunden.")
    return {"ok": True}


# --- Fristen --------------------------------------------------------------------------------------------------------

class DeadlineIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(DEADLINE_KINDS) + ")$")
    title: str = Field(min_length=1, max_length=200)
    due: date
    note: str | None = Field(None, max_length=300)


@router.get("/fristen")
def fristen(s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    t = today()
    return [home.deadline_dict(x, t) for x in home.deadlines(s, t, include_past=True)]


@router.post("/fristen")
def add_frist(body: DeadlineIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = Deadline(kind=body.kind, title=body.title.strip(), due=body.due, note=(body.note or "").strip() or None,
                 created_by=p.id)
    s.add(x)
    s.flush()
    return home.deadline_dict(x, today())


@router.delete("/fristen/{deadline_id}")
def delete_frist(deadline_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = s.get(Deadline, deadline_id)
    if x is None:
        raise HTTPException(404, "Nicht gefunden.")
    s.delete(x)
    return {"ok": True}
