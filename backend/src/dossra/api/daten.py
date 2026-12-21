"""Public data modules (Idee 17): the System page "Daten aus Bund und Kantonen" and the result groups in search."""

from __future__ import annotations

<<<<<<< HEAD
from collections.abc import Callable

=======
>>>>>>> origin/main
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit, jobs
from ..core.auth import Principal
from ..geodata import catalog, service
from ..geodata.catalog import ACCESS_TYPES, CANTONS, MODULES, PARTS
from ..geodata.fetchers import FETCHERS
<<<<<<< HEAD
from ..modules import licence
=======
>>>>>>> origin/main
from .deps import DB, admin, principal

router = APIRouter(tags=["daten"])

STATUS_BY_MODE = {
    "link": "Suche über Grundstücke und Karte",
    "later": "Abfrage pro Grundstück",
    "pending": "Noch nicht abgefragt: Zugang wird geklärt",
}


<<<<<<< HEAD
def part_info(p: catalog.Part, rows: dict, counts: dict, on: Callable[[str], bool]) -> dict:
=======
def _part(s: Session, p: catalog.Part, rows: dict, counts: dict) -> dict:
>>>>>>> origin/main
    row = rows.get(p.key)
    status = STATUS_BY_MODE.get(p.mode)
    if p.mode == "feed":
        status = row.last_status if row and row.last_status else "Noch nicht abgefragt"
    return {
        "key": p.key, "name": p.name, "description": p.description, "source": p.source,
        "access": {"key": p.access.key, "label": p.access.label, "icon": p.access.icon},
        "terms": p.terms, "terms_url": p.terms_url, "mode": p.mode, "own_search": p.own_search,
<<<<<<< HEAD
        "switched_on": row.enabled if row else p.default_on, "enabled": on(p.key),
=======
        "switched_on": row.enabled if row else p.default_on, "enabled": service.is_enabled(s, p.key, rows),
>>>>>>> origin/main
        "status": status, "last_ok": row.last_ok if row else None,
        "last_run": row.last_run_at.isoformat() if row and row.last_run_at else None,
        "items": counts.get(p.key, 0), "can_fetch": p.key in FETCHERS,
    }


@router.get("/api/admin/daten")
def overview(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    rows = service.settings(s)
    counts = service.item_counts(s)
<<<<<<< HEAD
    on = service.checker(s, rows)
=======
>>>>>>> origin/main
    built = {m.canton for m in MODULES if m.canton}
    return {
        "modules": [{
            "key": m.key, "name": m.name, "subtitle": m.subtitle, "canton": m.canton, "badge": m.badge,
<<<<<<< HEAD
            "enabled": on(m.key),
            "parts": [part_info(x, rows, counts, on) for x in m.parts],
=======
            "enabled": service.is_enabled(s, m.key, rows),
            "parts": [_part(s, x, rows, counts) for x in m.parts],
>>>>>>> origin/main
        } for m in MODULES],
        "cantons": [{"code": c, "name": n, "available": c in built} for c, n in CANTONS if c not in built],
        "access": [{"key": a.key, "label": a.label, "icon": a.icon,
                    "sources": list(dict.fromkeys(x.source for x in PARTS.values() if x.access.key == a.key))}
                   for a in ACCESS_TYPES],
    }


class Switch(BaseModel):
    enabled: bool


@router.put("/api/admin/daten/{key}")
def switch(key: str, body: Switch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    if not catalog.known(key):
        raise HTTPException(404, "Unbekanntes Modul.")
<<<<<<< HEAD
    canton = catalog.canton_of(key)
    licensed = licence.licensed_cantons(s)
    if body.enabled and canton and licensed is not None and canton not in licensed:
        raise HTTPException(402, f"Der Kanton {catalog.CANTON_NAMES[canton]} ist nicht lizenziert. Ein "
                                 "Lizenzschlüssel mit diesem Kanton schaltet ihn frei.")
=======
>>>>>>> origin/main
    service.set_enabled(s, key, body.enabled, p.id)
    audit.record(s, p.id, "daten.switch", key, enabled=body.enabled)
    return {"key": key, "enabled": service.is_enabled(s, key)}


@router.post("/api/admin/daten/{key}/abfragen")
def fetch_now(key: str, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    if key not in FETCHERS:
        raise HTTPException(404, "Dieser Teil wird nicht abgefragt.")
    if not service.is_enabled(s, key):
        raise HTTPException(409, "Zuerst einschalten.")
    job = jobs.enqueue(s, kind="daten.fetch", payload={"part": key}, dedupe_key=key, actor_id=str(p.id))
    return {"queued": job is not None}


@router.get("/api/daten/arten")
def kinds(s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Values for the "Art" filter in search: the parts with their own search that are on."""
    return [{"key": x.key, "name": x.name} for x in service.searchable_parts(s)]


@router.get("/api/daten/suche")
def search(q: str = Query("", max_length=500), art: list[str] | None = Query(None), s: Session = DB,
           p: Principal = Depends(principal)) -> dict:
    """Result groups from public data for a search. Only stored entries are searched here: nothing leaves the office."""
    keys = [k for a in art or [] for k in a.split(",") if k]
    return {"groups": service.search(s, q, keys or None)}
