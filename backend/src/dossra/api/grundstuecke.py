"""Grundstücke (Idee 16): parcel and building search, filters, Excel export and one parcel's summary.

    GET  /api/grundstuecke?q=&kanton=ZG,SZ&gemeinde=&zone=W2,W3&flaeche=800-2000&baujahr=1950-1980&projekt=mit|ohne
    GET  /api/grundstuecke/optionen          choices for the filter menus
    GET  /api/grundstuecke/export.xlsx       the same filters, as Excel
    GET  /api/grundstuecke/karte?bbox=w,s,e,n  every parcel on the visible part of the map (WGS84), not stored
    POST /api/grundstuecke/holen             add the parcel clicked on the map to the register
    GET  /api/grundstuecke/{id}              summary, buildings, our projects, Grundbuch card
    GET  /api/grundstuecke/{id}/daten        what the building-data modules say about it (modules/parcel_data.py)
    POST /api/grundstuecke/{id}/daten        ask the sources again
    POST /api/grundstuecke/{id}/aktualisieren  fetch the public data again
    GET, POST /api/grundstuecke/{id}/importe   exports from the canton, uploaded for this parcel
    GET, DELETE /api/grundstuecke/{id}/importe/{import id}   the original file; delete (uploader or admin)

A search for one specific thing (an E-GRID, an EGID, a coordinate, an address or "Gemeinde 1234") that is not in the
register yet is looked up online once and added (modules/parcels_online.py). A parcel number that fits several
municipalities ("877") returns them as ``online.candidates`` to choose from; only the chosen one is stored. The name of a
village or municipality lists the parcels around its centre (``place``); their ``id`` is null until one is opened
(POST /holen). Never owner data.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import replace
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import geodata
from ..core import audit
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Parcel, ParcelImport
from ..modules import parcel_data
from ..modules import parcel_imports as imports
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


def of_place(s: Session, query: pc.Query, f: pc.Filters) -> tuple[dict | None, str | None]:
    """The parcels around a village or municipality that was typed ("Brunnen"), or a German note why not."""
    if query.kind != "text" or len(query.text) < 3 or any(c.isdigit() for c in query.text) or not _online_allowed(s):
        return None, None
    on = geodata.checker(s)
    cantons = [k for k in ([k.upper() for k in f.kanton] or pc.CANTONS) if on(f"{k.lower()}.grundstuecke")]
    if not cantons:
        return None, None
    try:
        place = online.parcels_of_place(query.text, cantons)
    except online.LookupError_ as exc:
        return None, str(exc)
    if place:  # near a border the square also holds parcels of the next canton
        place = {**place, "items": [x for x in place["items"] if x["canton"] in cantons]}
    return place, None


@router.get("")
def search(q: str = Query("", max_length=200), f: pc.Filters = Depends(_filters),
           limit: int = Query(50, ge=1, le=pc.PAGE_MAX), offset: int = Query(0, ge=0),
           s: Session = DB, p: Principal = Depends(principal)) -> dict:
    query = pc.parse_query(q)
    out = pc.search(s, p, query, f, limit, offset)
    out["query"] = {"kind": query.kind, "text": query.text}
    out["online"] = None
    place, note = of_place(s, query, f)
    if place or note:
        rows = pc.place_rows(s, p, query, f, place["items"]) if place else []
        start = max(0, offset - out["total"])
        out["items"] += rows[start:start + limit - len(out["items"])]
        out["total"] += len(rows)
        out["online"] = {"found": False, "note": note}
        if place:
            out["place"] = {"name": place["name"], "canton": place["canton"], "of": place["of"], "size_m": online.PLACE_M,
                            "others": place["others"], "truncated": place["truncated"]}
        return out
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
    query = pc.parse_query(q)
    place, _ = of_place(s, query, f)
    rows = pc.place_rows(s, p, query, f, place["items"]) if place else []
    data = pc.export_xlsx(s, p, query, f, rows, online.SOURCE)
    name = f"Grundstuecke {date.today().isoformat()}.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/karte")
def on_map(bbox: str = Query(max_length=100), s: Session = DB, p: Principal = Depends(principal)) -> dict:
    try:
        west, south, east, north = (float(v) for v in bbox.split(","))
    except ValueError as exc:
        raise HTTPException(422, "Kartenausschnitt nicht lesbar.") from exc
    if not (45 < south < north < 48.5 and 5 < west < east < 11.5):
        raise HTTPException(422, "Der Kartenausschnitt liegt ausserhalb der Schweiz.")
    x1, y1 = pc.wgs84_to_lv95(south, west)
    x2, y2 = pc.wgs84_to_lv95(north, east)
    if max(x2 - x1, y2 - y1) > online.VIEW_MAX_M:
        raise HTTPException(422, "Der Kartenausschnitt ist zu gross.")
    if not _online_allowed(s):
        raise HTTPException(503, "Online-Abfragen sind ausgeschaltet.")
    try:
        found = online.parcels_in((x1, y1, x2, y2))
    except online.LookupError_ as exc:
        raise HTTPException(502, str(exc)) from exc
    on = geodata.checker(s)
    items = [x for x in found["items"] if not x["canton"] or on(f"{x['canton'].lower()}.grundstuecke")]
    return {"items": pc.add_register(s, p, items), "truncated": found["truncated"]}


class Clicked(BaseModel):
    egrid: str = Field(max_length=20)
    lat: float = Field(gt=45, lt=48.5)
    lon: float = Field(gt=5, lt=11.5)


@router.post("/holen")
def add_clicked(body: Clicked, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """The parcel under a click on the map: from the register, or looked up once and stored."""
    x = s.scalar(select(Parcel).where(Parcel.egrid == body.egrid.upper()))
    if x is None:
        if not _online_allowed(s):
            raise HTTPException(503, "Online-Abfragen sind ausgeschaltet.")
        e, n = pc.wgs84_to_lv95(body.lat, body.lon)
        try:
            data = online.lookup(pc.Query("coord", e=e, n=n), enabled=geodata.checker(s))
        except online.LookupError_ as exc:
            raise HTTPException(502, str(exc)) from exc
        if not data or data["egrid"] != body.egrid.upper():
            raise HTTPException(404, "Parzelle nicht gefunden. Klick weiter in ihre Mitte.")
        x = pc.upsert(s, data)
    return pc.detail(s, p, x)


def _get(s: Session, pid: uuid.UUID) -> Parcel:
    x = s.get(Parcel, pid)
    if x is None:
        raise HTTPException(404, "Grundstück nicht gefunden.")
    return x


@router.get("/{pid}")
def detail(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return pc.detail(s, p, _get(s, pid))


@router.get("/{pid}/daten")
def building_data(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _get(s, pid)
    parcel_data.request(s, x, actor_id=str(p.id))
    return {"sections": parcel_data.sections(s, x), "running": parcel_data.running(s, x)}


@router.post("/{pid}/daten")
def building_data_again(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _get(s, pid)
    parcel_data.request(s, x, force=True, actor_id=str(p.id))
    return {"sections": parcel_data.sections(s, x), "running": parcel_data.running(s, x)}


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


# --- exports from the canton (modules/parcel_imports.py) ----------------------------------------------------------------

@router.get("/{pid}/importe")
def list_imports(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return imports.overview(s, p, _get(s, pid))


@router.post("/{pid}/importe", status_code=201)
def add_import(pid: uuid.UUID, file: UploadFile, quelle: str = Form("", max_length=200), s: Session = DB,
               p: Principal = Depends(principal)) -> dict:
    x = _get(s, pid)
    data = file.file.read(imports.MAX_UPLOAD + 1)
    try:
        i = imports.save(s, p, x, file.filename or "Import", data, quelle)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit.record(s, p.id, "parcel.import", str(i.id), parcel=x.egrid, name=i.name, size=i.size)
    return imports.overview(s, p, x)


def _get_import(s: Session, pid: uuid.UUID, iid: uuid.UUID) -> ParcelImport:
    i = s.get(ParcelImport, iid)
    if i is None or i.parcel_id != pid:
        raise HTTPException(404, "Import nicht gefunden.")
    return i


@router.get("/{pid}/importe/{iid}")
def download_import(pid: uuid.UUID, iid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> FileResponse:
    i = _get_import(s, pid, iid)
    path = imports.file_path(i)
    if not path.is_file():
        raise HTTPException(404, "Die Datei fehlt im Datenordner.")
    return FileResponse(path, media_type=imports.MEDIA[i.ext], filename=i.name,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.delete("/{pid}/importe/{iid}")
def delete_import(pid: uuid.UUID, iid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    i = _get_import(s, pid, iid)
    if not imports.may_remove(p, i):
        raise HTTPException(403, "Nur wer die Datei importiert hat oder ein Administrator kann sie löschen.")
    audit.record(s, p.id, "parcel.import_delete", str(i.id), name=i.name)
    imports.remove(s, i)
    s.flush()
    return imports.overview(s, p, _get(s, pid))
