"""Grundstück tab: what free public sources say about a project's parcel, fetched once and kept with its date.

Flow: the tab asks for the data (api/site.py). If none is stored, or the project's address changed, a ``site.fetch``
job runs ``lookup()``: find the place from the address (or the EGRID), then ask each source in turn. Each source is
optional: if one does not answer or has nothing for the place, its section says "nicht gefunden" and the job logs a
Hinweis. Results go into ``project_site`` (one row per project) with the date, so later visits cost no outbound call.

Only the project's address, coordinates and EGRID leave the office. Nothing from the NAS. Off when
DOSSRA_OUTBOUND_ENABLED=false. Sources and their terms: docs/grundstueck.md.

Values are searchable: ``zone:W3``, ``es:II``, ``egrid:CH…``, ``parzelle:1234``, ``baugrundklasse:C`` find the files
of projects whose parcel matches (search/query.py, SITE_FIELDS).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import geodata
from ..core import joblog, jobs
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.db import session_scope
from ..core.jobs import JobContext, PermanentJobError
from ..core.models import Project, ProjectSite
from ..geo import geoadmin, oereb
from ..geo.geoadmin import GeoError
from ..search.index import fold
from . import project_types
from . import projects as proj

log = logging.getLogger("dossra.site")

# geo.admin.ch layers. Names and fields: https://api3.geo.admin.ch/rest/services/api/MapServer/<layer>
PARCEL_LAYER = "ch.kantone.cadastralwebmap-farbe"
GWR_LAYER = "ch.bfs.gebaeude_wohnungs_register"
ZONES_LAYER = "ch.are.bauzonen"
SOLAR_LAYER = "ch.bfe.solarenergie-eignung-daecher"
GROUND_LAYER = "ch.bafu.gefahren-baugrundklassen"  # seismische Baugrundklasse nach SIA 261 (field bgk)
# Shown as map pictures only: geo.admin.ch does not allow point queries on these (identify answers HTTP 400
# "No GeoTable was found", checked live 2026-12-21). Earthquake zones (ch.bafu.gefahren-gefaehrdungszonen) neither.
NOISE_DAY_LAYER = "ch.bafu.laerm-strassenlaerm_tag"
HAZARD_LAYER = "ch.bafu.gefaehrdungskarte-oberflaechenabfluss"

# Map pictures: one per button on the map card, layers bottom to top. Parcels always on top.
MAPS = {
    "zonen": ["ch.swisstopo.pixelkarte-grau", ZONES_LAYER, PARCEL_LAYER],
    "luftbild": ["ch.swisstopo.swissimage", PARCEL_LAYER],
    "laerm": ["ch.swisstopo.pixelkarte-grau", NOISE_DAY_LAYER, PARCEL_LAYER],
    "gefahren": ["ch.swisstopo.pixelkarte-grau", HAZARD_LAYER, PARCEL_LAYER],
}
# Maps that belong to a data part (geodata/catalog.py) are not fetched while the part is off.
MAP_PARTS = {"luftbild": "ch.karten", "laerm": "ch.gefahren", "gefahren": "ch.gefahren"}
MAP_CREDITS = {"zonen": "© swisstopo, ARE, Kantone", "luftbild": "© swisstopo", "laerm": "© swisstopo, BAFU",
               "gefahren": "© swisstopo, BAFU"}
MAP_WIDTH_M, MAP_HEIGHT_M = 300.0, 150.0  # metres shown around the parcel
MAP_PX = (1040, 520)

SOLAR_CLASS = {1: "gering", 2: "mittel", 3: "gut", 4: "sehr gut", 5: "hervorragend"}
# GWR codes (Merkmalskatalog GWR, BFS): energy source of heating 1 and building category.
GWR_ENERGY = {
    7500: "keine", 7501: "Luft (Wärmepumpe)", 7510: "Erdwärme", 7511: "Erdwärmesonde", 7512: "Erdregister",
    7513: "Wasser", 7520: "Gas", 7530: "Öl", 7540: "Holz", 7541: "Stückholz", 7542: "Holzpellets",
    7543: "Holzschnitzel", 7550: "Abwärme", 7560: "Elektrizität", 7570: "Sonne (thermisch)", 7580: "Fernwärme",
    7581: "Fernwärme (Hochtemperatur)", 7582: "Fernwärme (Niedertemperatur)", 7598: "unbestimmt", 7599: "andere",
}
GWR_CATEGORY = {1010: "Provisorische Unterkunft", 1020: "Wohngebäude", 1030: "Wohngebäude mit Nebennutzung",
                1040: "Gebäude mit teilweiser Wohnnutzung", 1060: "Gebäude ohne Wohnnutzung", 1080: "Sonderbau"}

PART = "grundstueck"  # the project part this module serves (modules/project_types.py)
REFRESH_DAYS = 180  # older data is fetched again when the tab is opened


# --- what the lookup starts from --------------------------------------------------------------------------------------

def query_for(p: Project) -> str | None:
    """EGRID if the project has one (exact), otherwise its address with the municipality."""
    if p.egrid and p.egrid.strip():
        return "egrid:" + p.egrid.strip().replace(" ", "").upper()
    parts = [x.strip() for x in (p.address, p.municipality) if x and x.strip()]
    if not parts or not p.address:
        return None
    text_ = ", ".join(parts)
    return text_ + (f" {p.canton}" if p.canton and p.canton not in text_ else "")


def site_dir(project_id: uuid.UUID) -> Path:
    return get_settings().data_dir / "site" / str(project_id)


# --- the lookup itself (no database: easy to test with recorded answers) ------------------------------------------

def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _int(v) -> int | None:
    f = _num(v)
    return int(f) if f is not None else None


def _outer_ring(geometry: dict | None) -> list[list[float]] | None:
    if not geometry:
        return None
    coords = geometry.get("coordinates")
    if geometry.get("type") == "Polygon" and coords:
        ring = coords[0]
    elif geometry.get("type") == "MultiPolygon" and coords:
        ring = max((poly[0] for poly in coords if poly), key=len)
    elif "rings" in geometry and geometry["rings"]:  # esrijson
        ring = geometry["rings"][0]
    else:
        return None
    step = max(1, len(ring) // 200)
    return [[round(x, 2), round(y, 2)] for x, y, *_ in ring[::step]]


def _centre(ring: list[list[float]]) -> tuple[float, float]:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def locate(c: httpx.Client, query: str) -> dict | None:
    """{label, e, n} for an address or "egrid:CH…", or None."""
    if query.startswith("egrid:"):
        egrid = query[6:]
        for f in geoadmin.find(c, PARCEL_LAYER, "egris_egrid", egrid, geometry=True):
            ring = _outer_ring(f.geometry)
            if ring:
                e, n = _centre(ring)
                return {"label": f"EGRID {egrid}", "e": e, "n": n}
        return None
    hits = geoadmin.search_locations(c, query, origins="address", limit=3)
    return hits[0] if hits else None


def _parcel(c: httpx.Client, e: float, n: float) -> dict | None:
    for f in geoadmin.identify(c, [PARCEL_LAYER], e, n, geometry=True):
        a = f.attributes
        if a.get("egris_egrid") or a.get("number"):
            return {"egrid": a.get("egris_egrid"), "number": a.get("number"), "identnd": a.get("identnd"),
                    "canton": a.get("ak"), "polygon": _outer_ring(f.geometry)}
    return None


def _buildings(c: httpx.Client, egrid: str | None, e: float, n: float) -> list[dict]:
    feats = geoadmin.find(c, GWR_LAYER, "egrid", egrid) if egrid else []
    if not feats:
        feats = geoadmin.identify(c, [GWR_LAYER], e, n, tolerance=15)
    out: dict[str, dict] = {}
    for f in feats:
        a = f.attributes
        egid = str(a.get("egid") or "").strip()
        if not egid or egid in out:
            continue
        energy = _int(a.get("genh1"))
        out[egid] = {
            "egid": egid, "address": a.get("strname_deinr") or "", "year": _int(a.get("gbauj")),
            "flats": _int(a.get("ganzwhg")), "floors": _int(a.get("gastw")), "area": _int(a.get("garea")),
            "category": GWR_CATEGORY.get(_int(a.get("gkat")) or 0), "heating": GWR_ENERGY.get(energy or 0),
            "e": _num(a.get("gkode")), "n": _num(a.get("gkodn")),
        }
    return list(out.values())[:10]


def _solar(c: httpx.Client, e: float, n: float) -> dict | None:
    faces = [f.attributes for f in geoadmin.identify(c, [SOLAR_LAYER], e, n, tolerance=8)]
    classes = [_int(a.get("klasse")) for a in faces if _int(a.get("klasse"))]
    if not classes:
        return None
    best = max(classes)
    kwh = sum(_num(a.get("stromertrag")) or 0 for a in faces if (_int(a.get("klasse")) or 0) >= 3)
    return {"class": best, "label": SOLAR_CLASS.get(best, str(best)), "mwh": round(kwh / 1000, 1) if kwh else None}


_GROUND = re.compile(r"^[A-F]$")


def _ground_class(c: httpx.Client, e: float, n: float) -> str | None:
    """Seismic ground class A to F (SIA 261). Where the map has no class, nothing is said."""
    for f in geoadmin.identify(c, [GROUND_LAYER], e, n):
        v = str(f.attributes.get("bgk") or "").strip().upper()
        if _GROUND.match(v):
            return v
    return None


def _zone_fallback(c: httpx.Client, e: float, n: float) -> str | None:
    for f in geoadmin.identify(c, [ZONES_LAYER], e, n):
        a = f.attributes
        label = a.get("ch_bez_d") or a.get("bez_d") or a.get("label")
        if label:
            return str(label)
    return None


def lookup(c: httpx.Client, query: str, *, with_maps: bool = True,
           enabled: Callable[[str], bool] = lambda key: True) -> dict:
    """Ask every source for one place. Returns the ``data`` stored in project_site, plus ``notes`` (one per source
    that failed or had nothing) and ``maps`` (name -> PNG bytes, saved by the caller). ``enabled`` is
    ``geodata.checker(s)``: sources whose data part or canton is off are not asked."""
    notes: list[str] = []
    joblog.step("Ort suchen")
    loc = locate(c, query)
    if loc is None:
        raise LookupError("Adresse nicht gefunden" if not query.startswith("egrid:") else "EGRID nicht gefunden")
    e, n = loc["e"], loc["n"]
    log.info("Ort: %s (%.0f / %.0f)", loc["label"], e, n)

    def attempt(name: str, fn, *args):
        try:
            value = fn(*args)
        except GeoError as exc:
            notes.append(f"{name}: {exc}")
            log.warning("%s: %s", name, exc)
            return None
        if value in (None, [], {}):
            log.warning("%s: nichts gefunden", name)
        else:
            log.info("%s: gefunden", name, extra=joblog.OK)
        return value

    joblog.step("Parzelle")
    parcel = attempt("Parzelle", _parcel, c, e, n) or {}
    egrid = parcel.get("egrid")

    joblog.step("ÖREB-Kataster")
    canton = (parcel.get("canton") or "").upper()
    service = None
    if canton and not enabled(f"{canton.lower()}.grundstuecke"):
        notes.append(f"ÖREB-Kataster: Kanton {canton} ist ausgeschaltet oder nicht lizenziert")
        log.info("ÖREB-Kataster: Kanton %s ausgeschaltet oder nicht lizenziert", canton)
    else:
        service = attempt("ÖREB-Dienst", oereb.service_for, c, e, n)
    summary = None
    if service and egrid:
        raw = attempt("ÖREB-Auszug", oereb.extract_json, c, service["base"], egrid)
        if raw:
            summary = oereb.summarize(raw)
    elif service and not egrid:
        hits = attempt("ÖREB-Parzelle", oereb.getegrid, c, service["base"], e, n) or []
        if hits:
            egrid = hits[0]["egrid"]
            parcel.setdefault("number", hits[0]["number"])
            raw = attempt("ÖREB-Auszug", oereb.extract_json, c, service["base"], egrid)
            summary = oereb.summarize(raw) if raw else None

    joblog.step("Gebäude und Umgebung")
    buildings = (attempt("Gebäude (GWR)", _buildings, c, egrid, e, n) or []) if enabled("ch.gwr") else []
    be, bn = (buildings[0]["e"], buildings[0]["n"]) if buildings and buildings[0]["e"] else (e, n)
    zone_label = (summary or {}).get("zone_label") or attempt("Bauzonen Schweiz", _zone_fallback, c, e, n)
    data = {
        "location": loc,
        "parcel": {
            "number": parcel.get("number") or (summary or {}).get("number"), "egrid": egrid,
            "municipality": (service or {}).get("municipality") or (summary or {}).get("municipality"),
            "canton": parcel.get("canton") or (service or {}).get("canton") or (summary or {}).get("canton"),
            "area": (summary or {}).get("area"), "polygon": parcel.get("polygon"),
        },
        "zone": {"code": (summary or {}).get("zone"), "label": zone_label, "documents": (summary or {}).get(
            "documents", []), "source": "ÖREB-Kataster" if summary else ("Bauzonen Schweiz (ARE)" if zone_label else None)},
        "oereb": {"service": (service or {}).get("base"), "created": (summary or {}).get("created"),
                  "es": (summary or {}).get("es"), "themes": (summary or {}).get("themes", [])} if summary else None,
        "buildings": buildings,
        "height": attempt("Terrainhöhe", geoadmin.height, c, e, n),
        "solar": attempt("Solarpotenzial", _solar, c, be, bn) if enabled("ch.sonne") else None,
        "ground_class": attempt("Baugrundklasse", _ground_class, c, e, n) if enabled("ch.gefahren") else None,
    }
    maps: dict[str, bytes] = {}
    if with_maps:
        joblog.step("Karten")
        bbox = (e - MAP_WIDTH_M / 2, n - MAP_HEIGHT_M / 2, e + MAP_WIDTH_M / 2, n + MAP_HEIGHT_M / 2)
        data["map"] = {"bbox": list(bbox), "credits": MAP_CREDITS, "layers": []}
        for name, layers in MAPS.items():
            if name in MAP_PARTS and not enabled(MAP_PARTS[name]):
                continue
            png = attempt(f"Karte {name}", geoadmin.map_image, c, layers, bbox, *MAP_PX)
            if png:
                maps[name] = png
                data["map"]["layers"].append(name)
    data["notes"] = notes
    return {"data": data, "maps": maps}


# --- stored rows, job and search ------------------------------------------------------------------------------------

def request(s: Session, project: Project, *, force: bool = False, actor_id: str | None = None) -> ProjectSite | None:
    """Start a fetch if there is no data yet, the address changed, the data is old, or ``force``. Returns the row."""
    q = query_for(project)
    row = s.get(ProjectSite, project.id)
    if q is None or not get_settings().outbound_enabled:
        return row
    # Only types with the Grundstück part fetch, and only while their module may start new work (Idee 22). An ended
    # module keeps what was fetched, read-only.
    if not project_types.part_writable(s, project.type, PART):
        return row
    stale = row is not None and row.fetched_at is not None and (datetime.now(UTC) - row.fetched_at).days > REFRESH_DAYS
    if row is not None and row.query == q and not force and not stale:
        return row
    if row is None:
        row = ProjectSite(project_id=project.id, query=q, status="laeuft")
        s.add(row)
    else:
        row.query, row.status, row.error = q, "laeuft", None
    s.flush()
    jobs.enqueue(s, kind="site.fetch", payload={"project_id": str(project.id)}, dedupe_key=str(project.id),
                 actor_id=actor_id, max_attempts=3)
    return row


@jobs.handler("site.fetch")
def fetch_job(ctx: JobContext) -> dict:
    pid = uuid.UUID(ctx.payload["project_id"])
    if not get_settings().outbound_enabled:
        raise PermanentJobError("Externe Abfragen sind ausgeschaltet (DOSSRA_OUTBOUND_ENABLED=false).")
    with session_scope() as s:
        row = s.get(ProjectSite, pid)
        if row is None:
            raise PermanentJobError("Projekt gelöscht")
        x = s.get(Project, pid)
        if x is None or not project_types.part_writable(s, x.type, PART):
            if row.fetched_at:
                row.status, row.error = "fertig", None
            else:
                row.status, row.error = "fehler", "Dieser Projekttyp hat kein Grundstück, oder sein Modul ist abgelaufen."
            return {"skipped": "licence"}
        query = row.query
        enabled = geodata.checker(s)
    try:
        with geoadmin.client() as c:
            result = lookup(c, query, enabled=enabled)
    except LookupError as exc:
        with session_scope() as s:
            row = s.get(ProjectSite, pid)
            if row is not None and row.query == query:
                row.status, row.error, row.fetched_at = "fehler", str(exc), datetime.now(UTC)
        raise PermanentJobError(str(exc)) from exc
    except GeoError as exc:
        with session_scope() as s:
            row = s.get(ProjectSite, pid)
            if row is not None and row.query == query:
                row.status, row.error = "fehler", f"geo.admin.ch nicht erreichbar ({exc})"
        raise  # retried with back-off

    folder = site_dir(pid)
    folder.mkdir(parents=True, exist_ok=True)
    for name, png in result["maps"].items():
        (folder / f"karte-{name}.png").write_bytes(png)
    data = result["data"]
    with session_scope() as s:
        row = s.get(ProjectSite, pid)
        if row is None or row.query != query:  # deleted, or the address changed meanwhile: a new job follows
            return {"skipped": "Adresse geändert"}
        row.data, row.status, row.error, row.fetched_at = data, "fertig", None, datetime.now(UTC)
        row.egrid = (data["parcel"].get("egrid") or None)
        row.parcel = str(data["parcel"].get("number") or "") or None
        row.zone = data["zone"].get("code")
        row.es = (data.get("oereb") or {}).get("es")
        row.ground_class = data.get("ground_class")
    return {"egrid": data["parcel"].get("egrid"), "notes": len(data["notes"])}


def fetch_oereb_pdf(s: Session, row: ProjectSite) -> Path:
    """Get the official extract from the canton and keep it with the project (never on the NAS, Mike 2026-12-21)."""
    base = ((row.data or {}).get("oereb") or {}).get("service")
    egrid = row.egrid
    if not base or not egrid:
        raise LookupError("Für dieses Grundstück ist kein ÖREB-Auszug verfügbar.")
    with geoadmin.client() as c:
        pdf = oereb.extract_pdf(c, base, egrid)
    now = datetime.now(UTC)
    name = f"OEREB-Auszug_{egrid}_{now:%Y-%m-%d}.pdf"
    folder = site_dir(row.project_id)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("OEREB-Auszug_*.pdf"):
        old.unlink()
    (folder / name).write_bytes(pdf)
    row.oereb_pdf_at, row.oereb_pdf_name = now, name
    return folder / name


# Search fields (search/query.py): the person writes zone:W3, Dossra finds the files of projects on such parcels.
SITE_FIELDS = {"zone": "zone", "es": "es", "empfindlichkeitsstufe": "es", "egrid": "egrid", "parzelle": "parcel",
               "baugrundklasse": "ground_class"}


def resolve_field(s: Session, p: Principal, field: str, value: str) -> list[str]:
    """Numbers (lowercase) of the projects this person may see whose stored site value matches."""
    col = SITE_FIELDS[field]
    want = fold(value.strip()).lower().replace(" ", "")
    if col == "es":
        want = {"1": "i", "2": "ii", "3": "iii", "4": "iv"}.get(want, want)
    visible = proj.visible_query(p).subquery()
    with_part = [t.id for t in project_types.TYPES if PART in t.parts]  # a Tech project has no parcel fields
    rows = s.execute(select(Project.number, getattr(ProjectSite, col)).join(
        ProjectSite, ProjectSite.project_id == Project.id).where(Project.id.in_(select(visible.c.id)),
                                                                Project.type.in_(with_part))).all()
    return [number.lower() for number, v in rows if v and fold(str(v)).lower().replace(" ", "") == want]
