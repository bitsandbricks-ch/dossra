"""Grundstück tab of a project: parcel, zone, ÖREB, building and surroundings from free public sources.

Everyone who may see the project may see this tab and ask for a refresh. The data is fetched by the ``site.fetch``
job (modules/site.py) and kept with its date; this API only reads the stored row and starts the job when needed.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..core import audit
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Project, ProjectSite
from ..geo.geoadmin import GeoError
from ..modules import project_types, site
from ..modules import projects as proj
from .deps import DB, principal

router = APIRouter(prefix="/api/projects/{pid}/grundstueck", tags=["grundstueck"])


def _project(s: Session, p: Principal, pid: uuid.UUID) -> Project:
    x = proj.get_visible(s, p, pid)
    if x is None:
        raise HTTPException(404, "Projekt nicht gefunden.")
    if not project_types.has_part(x.type, site.PART):
        raise HTTPException(404, f"Projekte vom Typ {project_types.label(x.type)} haben keinen Grundstück-Reiter.")
    return x


def _writable(s: Session, x: Project) -> None:
    """New fetches only while the type's module may start new work. Reading what is stored always works."""
    if not project_types.part_writable(s, x.type, site.PART):
        raise HTTPException(402, f"Das Modul {project_types.label(x.type)} ist abgelaufen. Die Grundstücksdaten "
                                 "bleiben lesbar, neu abrufen geht nicht mehr.")


def baudaten(canton: str | None) -> list[dict]:
    """The "Baudaten" box: official free sources for building data, as links. Values only where Dossra fetched them;
    nothing here is invented."""
    kt = canton or "CH"
    return [
        {"icon": "₣", "title": "Baupreisindex", "detail": "BFS, halbjährlich, nach Grossregion",
         "url": "https://www.bfs.admin.ch/bfs/de/home/statistiken/preise/baupreise.html"},
        {"icon": "♺", "title": "KBOB Ökobilanzdaten", "detail": "Baumaterialien, Gebäudetechnik",
         "url": "https://www.kbob.admin.ch/de/oekobilanzdaten-im-baubereich"},
        {"icon": "§", "title": "Baugesuche in der Nähe", "detail": f"Amtsblatt Kanton {kt}",
         "url": "https://www.amtsblattportal.ch"},
        {"icon": "⚑", "title": "Ausschreibungen (simap)", "detail": f"Kanton {kt}", "url": "https://www.simap.ch"},
    ]


def _out(x: Project, row: ProjectSite | None, writable: bool = True) -> dict:
    if not get_settings().outbound_enabled and row is None:
        status = "aus"
    elif row is None and site.query_for(x) is None:
        status = "keine_adresse"
    elif row is None:
        status = "laeuft" if writable else "modul_aus"  # an ended module starts no fetch
    else:
        status = row.status
    data = row.data if row is not None else {}
    canton = (data.get("parcel") or {}).get("canton") or x.canton
    return {
        "status": status, "query": row.query if row else site.query_for(x), "error": row.error if row else None,
        "fetched_at": row.fetched_at.isoformat() if row and row.fetched_at else None, "data": data or None,
        "search": {"zone": row.zone, "es": row.es, "egrid": row.egrid, "parzelle": row.parcel,
                   "baugrundklasse": row.ground_class} if row else None,
        "oereb_pdf": {"name": row.oereb_pdf_name, "at": row.oereb_pdf_at.isoformat()}
        if row and row.oereb_pdf_name else None,
        "baudaten": baudaten(canton), "outbound": get_settings().outbound_enabled,
        "writable": writable,
    }


@router.get("")
def get_site(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _project(s, p, pid)
    return _out(x, site.request(s, x, actor_id=str(p.id)), project_types.part_writable(s, x.type, site.PART))


@router.post("/aktualisieren")
def refresh_site(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _project(s, p, pid)
    _writable(s, x)
    if not get_settings().outbound_enabled:
        raise HTTPException(503, "Externe Abfragen sind ausgeschaltet.")
    if site.query_for(x) is None:
        raise HTTPException(409, "Das Projekt hat weder Adresse noch E-GRID.")
    return _out(x, site.request(s, x, force=True, actor_id=str(p.id)))


@router.get("/karte/{name}")
def map_picture(pid: uuid.UUID, name: str, s: Session = DB, p: Principal = Depends(principal)) -> FileResponse:
    _project(s, p, pid)
    if name not in site.MAPS:
        raise HTTPException(404, "Karte nicht gefunden.")
    f = site.site_dir(pid) / f"karte-{name}.png"
    if not f.is_file():
        raise HTTPException(404, "Karte nicht gefunden.")
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/oereb-pdf")
def fetch_oereb_pdf(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _project(s, p, pid)
    _writable(s, x)
    row = s.get(ProjectSite, x.id)
    if not get_settings().outbound_enabled:
        raise HTTPException(503, "Externe Abfragen sind ausgeschaltet.")
    if row is None or row.status != "fertig":
        raise HTTPException(409, "Die Grundstücksdaten sind noch nicht geladen.")
    try:
        site.fetch_oereb_pdf(s, row)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    except GeoError as exc:
        raise HTTPException(502, f"Der ÖREB-Kataster antwortet nicht ({exc}). Versuch es später nochmals.") from exc
    audit.record(s, p.id, "project.oereb_pdf", str(x.id), egrid=row.egrid)
    return _out(x, row)


@router.get("/oereb-pdf")
def download_oereb_pdf(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> FileResponse:
    x = _project(s, p, pid)
    row = s.get(ProjectSite, x.id)
    f = site.site_dir(pid) / row.oereb_pdf_name if row and row.oereb_pdf_name else None
    if f is None or not f.is_file():
        raise HTTPException(404, "Noch kein ÖREB-Auszug abgelegt.")
    return FileResponse(f, media_type="application/pdf", filename=row.oereb_pdf_name)
