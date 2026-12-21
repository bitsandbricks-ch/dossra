"""Grundstücke (Idee 16): parcel and building search, filters, Excel export and one parcel's summary.

    GET  /api/grundstuecke?q=&kanton=ZG,SZ&gemeinde=&zone=W2,W3&flaeche=800-2000&baujahr=1950-1980&projekt=mit|ohne
    GET  /api/grundstuecke/optionen          choices for the filter menus
    GET  /api/grundstuecke/export.xlsx       the same filters, as Excel
    GET  /api/grundstuecke/{id}              summary, buildings, our projects, Grundbuch card
    POST /api/grundstuecke/{id}/aktualisieren  fetch the public data again

A search for one specific thing (an E-GRID, an EGID, a coordinate, an address or "Gemeinde 1234") that is not in the
register yet is looked up online once and added (modules/parcels_online.py). A parcel number that fits several
municipalities ("877") returns them as ``online.candidates`` to choose from; only the chosen one is stored. Never owner
data.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import geodata
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Parcel
from ..modules import parcels as pc
from ..modules import parcels_online as online
from .deps import DB, principal

router = APIRouter(prefix="/api/grundstuecke", tags=["grundstuecke"])
log = logging.getLogger(__name__)


def _filters(kanton: str | None = None, gemeinde: str | None = None, zone: str | None = None,
             flaeche: str | None = None, baujahr: str | None = None,
             projekt: str | None = Query(None, pattern="^(mit|ohne)$")) -> pc.Filters:
    try:
        return pc.Filters(kanton=pc.split_list(kanton), gemeinde=pc.split_list(gemeinde), zone=pc.split_list(zone),
                          flaeche=pc.parse_range(flaeche), baujahr=pc.parse_range(baujahr), projekt=projekt)
    except ValueError as exc:
        raise HTTPException(422, "Filter nicht lesbar.") from exc


def _online_allowed(s: Session, canton: str | None = None) -> bool:
    """Outbound lookups on, the data parts switched on, and the canton (if known) licensed and switched on."""
    if not get_settings().outbound_enabled:
        return False
    on = geodata.checker(s)
    return on("ch.gwr") and (canton is None or on(f"{canton.lower()}.grundstuecke"))


def fetch_online(s: Session, query: pc.Query) -> tuple[Parcel | None, str | None]:
    """Look one parcel up online and store it. Returns the parcel or a German note why not."""
    if not _online_allowed(s):
        return None, "Online-Abfragen sind ausgeschaltet."
    try:
        data = online.lookup(query, enabled=geodata.checker(s))
    except online.LookupError_ as exc:
        return None, str(exc)
    if not data:
        return None, "Online nichts gefunden."
    return pc.upsert(s, data), None


def search_number(s: Session, query: pc.Query, f: pc.Filters, stored: set[str]) -> tuple[Parcel | None, dict]:
    """A parcel number that the register does not settle. Returns the parcel that was fetched and stored (when the
    municipality makes it unique, or it is a street address), and what to tell the person."""
    if not _online_allowed(s):
        return None, {"found": False, "note": "Online-Abfragen sind ausgeschaltet."}
    if not query.place and len(f.gemeinde) == 1:
        query = replace(query, place=pc.split_canton(f.gemeinde[0])[0])
    try:
        found, more = online.find_parcels(query, [k.upper() for k in f.kanton])
    except online.LookupError_ as exc:
        return None, {"found": False, "note": str(exc)}
    on = geodata.checker(s)
    allowed = [h for h in found if on(f"{h['canton'].lower()}.grundstuecke")]
    if found and not allowed:
        off = ", ".join(sorted({h["canton"] for h in found}))
        return None, {"found": False, "note": f"Nur in Kantonen gefunden, die ausgeschaltet oder nicht lizenziert "
                                              f"sind: {off} (System › Module und Lizenz)."}
    found = allowed
    hit = online.exact(query, found)
    if hit or not found:
        if not hit and not query.place:
            return None, {"found": False, "note": "Online nichts gefunden."}
        x, note = fetch_online(s, pc.Query("egrid", hit["egrid"], egrid=hit["egrid"]) if hit else query)
        return x, {"found": x is not None, "note": note}
    return None, {"found": False, "note": None, "more": more,
                  "candidates": [h for h in found if h["egrid"] not in stored]}


@router.get("")
def search(q: str = Query("", max_length=200), f: pc.Filters = Depends(_filters),
           limit: int = Query(50, ge=1, le=pc.PAGE_MAX), offset: int = Query(0, ge=0),
           s: Session = DB, p: Principal = Depends(principal)) -> dict:
    query = pc.parse_query(q)
    out = pc.search(s, p, query, f, limit, offset)
    out["query"] = {"kind": query.kind, "text": query.text}
    out["online"] = None
    x = None
    if offset == 0 and query.number:
        if not pc.is_stored(query, out["items"]):
            x, out["online"] = search_number(s, query, f, {i["egrid"] for i in out["items"]})
    elif offset == 0 and out["total"] == 0 and (query.kind != "text" or len(query.text) >= 6):
        x, note = fetch_online(s, query)
        out["online"] = {"found": x is not None, "note": note}
    if x is not None:
        out.update(pc.search(s, p, pc.Query("egrid", x.egrid, egrid=x.egrid), f, limit, 0))
    return out


@router.get("/optionen")
def options(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return pc.options(s, p)


@router.get("/export.xlsx")
def export(q: str = Query("", max_length=200), f: pc.Filters = Depends(_filters), s: Session = DB,
           p: Principal = Depends(principal)) -> Response:
    data = pc.export_xlsx(s, p, pc.parse_query(q), f)
    name = f"Grundstuecke {date.today().isoformat()}.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _get(s: Session, pid: uuid.UUID) -> Parcel:
    x = s.get(Parcel, pid)
    if x is None:
        raise HTTPException(404, "Grundstück nicht gefunden.")
    return x


@router.get("/{pid}")
def detail(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return pc.detail(s, p, _get(s, pid))


@router.post("/{pid}/aktualisieren")
def refresh(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _get(s, pid)
    if x.e is None or x.n is None:
        raise HTTPException(409, "Für dieses Grundstück ist kein Punkt bekannt.")
    if not _online_allowed(s, x.canton):
        raise HTTPException(503, "Online-Abfragen sind ausgeschaltet.")
    try:
        data = online.lookup(pc.Query("coord", e=x.e, n=x.n), enabled=geodata.checker(s))
    except online.LookupError_ as exc:
        raise HTTPException(502, str(exc)) from exc
    if not data or data["egrid"] != x.egrid:
        raise HTTPException(404, "Online nicht mehr gefunden.")
    return pc.detail(s, p, pc.upsert(s, data))
