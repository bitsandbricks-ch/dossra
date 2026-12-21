"""Grundstücke (Idee 16): find parcels and buildings by address, parcel number, E-GRID, building ID (EGID) or
coordinate, filter them and export them to Excel.

Where the data comes from
    Every parcel in the ``parcel`` table was looked up once (modules/parcels_online.py: geo.admin.ch, the federal
    building register GWR and the canton's ÖREB cadastre) or loaded as demo data. Lookups are cached here so the
    filters work without asking the federal servers again; ``refresh_after`` says when a parcel is fetched again.

What is never stored
    Owner names. They are personal data and stay with the canton's land register: the Grundbuch card only links to
    the canton's official owner lookup (data/grundbuch_links.json) and lists land-register extracts the office has
    already filed in its project folders (and only those the person may open on the NAS).
"""

from __future__ import annotations

import io
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cache
from importlib import resources
from typing import Any

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.access import EVERYONE
from ..core.auth import Principal
from ..core.models import Document, Parcel, ParcelBuilding, Project, ProjectFolder
from ..geo import gwr
from ..search.index import fold
from . import projects as proj

REFRESH_AFTER = timedelta(days=30)
PAGE_MAX = 200
EXPORT_MAX = 5000

# --- reading what was typed -------------------------------------------------------------------------------------------

EGRID_RE = re.compile(r"^CH[0-9A-Z]{12}$", re.I)
EGID_RE = re.compile(r"^(?:egid[:\s]*)?(\d[\d' ]{4,})$", re.I)
LV95_RE = re.compile(r"^(2['\d]{6,9}(?:\.\d+)?)[\s,;/]+(1['\d]{6,9}(?:\.\d+)?)$")
WGS84_RE = re.compile(r"^(4[5-8]\.\d+)[\s,;/]+(\d{1,2}\.\d+)$")
PARCEL_RE = re.compile(r"^(?:(?:parzelle|grundstück|grundstueck|gb|kat\.?|nr\.?)\s+)?(?P<place>[^\d,]*?)[\s,]*"
                       r"(?:(?:gb|nr\.?|parzelle)\s*)?(?P<nr>(?:(?<![^\s,])[a-z]{2})?\d+[\w/.-]*)$", re.I)
NUMBER_FIRST_RE = re.compile(r"^(?:(?:parzelle|grundstück|grundstueck|gb|kat\.?|nr\.?)\s+)?(?P<nr>\d+)[\s,]+"
                             r"(?:in\s+)?(?P<place>[^\d,]+)$", re.I)
CANTONS = ("AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE", "NW", "OW", "SG", "SH", "SO",
           "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH")


@dataclass
class Query:
    """What the person typed, read as one of: egrid, egid, coord (LV95 e/n), text (address or "Gemeinde 1234")."""

    kind: str
    text: str = ""
    egrid: str | None = None
    egid: int | None = None
    e: float | None = None
    n: float | None = None
    place: str | None = None
    number: str | None = None
    canton: str | None = None


def split_canton(place: str | None) -> tuple[str | None, str | None]:
    """'Küssnacht SZ' or 'Küssnacht (SZ)' -> ('Küssnacht', 'SZ'); 'SZ' -> (None, 'SZ')."""
    words = (place or "").replace("(", " ").replace(")", " ").replace(",", " ").split()
    canton = words.pop() if words and words[-1] in CANTONS else None
    return " ".join(words) or None, canton


def wgs84_to_lv95(lat: float, lon: float) -> tuple[float, float]:
    """swisstopo's approximate formula (about 1 m off), enough to find the parcel under a point."""
    p = (lat * 3600 - 169028.66) / 10000
    lam = (lon * 3600 - 26782.5) / 10000
    e = 2600072.37 + 211455.93 * lam - 10938.51 * lam * p - 0.36 * lam * p**2 - 44.54 * lam**3
    n = 1200147.07 + 308807.95 * p + 3745.25 * lam**2 + 76.63 * p**2 - 194.56 * lam**2 * p + 119.79 * p**3
    return e, n


def lv95_to_wgs84(e: float, n: float) -> tuple[float, float]:
    """swisstopo's approximate formula back: (lat, lon), for the map."""
    y, x = (e - 2600000) / 1e6, (n - 1200000) / 1e6
    lam = 2.6779094 + 4.728982 * y + 0.791484 * y * x + 0.1306 * y * x**2 - 0.0436 * y**3
    phi = 16.9023892 + 3.238272 * x - 0.270978 * y**2 - 0.002528 * x**2 - 0.0447 * y**2 * x - 0.0140 * x**3
    return round(phi * 100 / 36, 6), round(lam * 100 / 36, 6)


def parse_query(q: str) -> Query:
    t = " ".join(q.strip().split())
    if not t:
        return Query("text")
    compact = t.replace(" ", "")
    if EGRID_RE.match(compact):
        return Query("egrid", t, egrid=compact.upper())
    if m := LV95_RE.match(t):
        return Query("coord", t, e=float(m[1].replace("'", "")), n=float(m[2].replace("'", "")))
    if m := WGS84_RE.match(t):
        e, n = wgs84_to_lv95(float(m[1]), float(m[2]))
        return Query("coord", t, e=e, n=n)
    if (m := EGID_RE.match(t)) and (t.lower().startswith("egid") or len(re.sub(r"\D", "", m[1])) >= 6):
        # A bare number of 6+ digits is a building ID; parcel numbers are shorter.
        return Query("egid", t, egid=int(re.sub(r"\D", "", m[1])))
    query = Query("text", t)
    if m := PARCEL_RE.match(t) or NUMBER_FIRST_RE.match(t):
        query.number = m["nr"].upper() if m["nr"][0].isalpha() else m["nr"]
        query.place, query.canton = split_canton(m["place"])
    return query


# --- searching the register -------------------------------------------------------------------------------------------

@dataclass
class Filters:
    kanton: list[str] = field(default_factory=list)
    gemeinde: list[str] = field(default_factory=list)
    zone: list[str] = field(default_factory=list)
    flaeche: tuple[int | None, int | None] = (None, None)
    baujahr: tuple[int | None, int | None] = (None, None)
    projekt: str | None = None  # 'mit' | 'ohne'


def parse_range(value: str | None) -> tuple[int | None, int | None]:
    """'800-2000', '800-', '-2000' or '1962' -> (low, high)."""
    if not value:
        return None, None
    v = value.replace("'", "").replace("–", "-").strip()
    if "-" not in v:
        return (int(v), int(v)) if v.isdigit() else (None, None)
    lo, hi = (x.strip() for x in v.split("-", 1))
    return (int(lo) if lo.isdigit() else None), (int(hi) if hi.isdigit() else None)


def split_list(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def _folded(col: Any) -> ColumnElement:
    """lower() with ä/ö/ü written as ae/oe/ue, to compare with ``fold(text).lower()``."""
    x = func.lower(func.coalesce(col, ""))
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("è", "e")):
        x = func.replace(x, a, b)
    return x


def _word(w: str) -> str:
    return "%" + fold(w).lower().replace("\\", "").replace("%", "").replace("_", "") + "%"


def _has_word(hay: ColumnElement, w: str) -> ColumnElement:
    """The word is in the text. Numbers match whole numbers only: 877 finds neither 1877 nor 8771."""
    if w[0].isdigit():
        return hay.regexp_match(r"(^|\D)" + re.escape(fold(w).lower()) + r"(?!\d)")
    return hay.like(_word(w))


def visible_project_egrids(p: Principal):
    return proj.visible_query(p).where(Project.egrid.is_not(None)).with_only_columns(Project.egrid)


def oldest_year():
    """The construction year shown for a parcel: its oldest building."""
    return (select(func.min(ParcelBuilding.year)).where(ParcelBuilding.parcel_id == Parcel.id)
            .correlate(Parcel).scalar_subquery())


def _match(query: Query) -> ColumnElement | None:
    if query.kind == "egrid":
        return Parcel.egrid == query.egrid
    if query.kind == "egid":
        return exists().where(ParcelBuilding.parcel_id == Parcel.id, ParcelBuilding.egid == query.egid)
    if query.kind == "coord":
        # The nearest stored point within 150 m; parcels have no outline here.
        return func.sqrt(func.pow(Parcel.e - query.e, 2) + func.pow(Parcel.n - query.n, 2)) < 150
    if not query.text:
        return None
    building_addr = (select(func.string_agg(ParcelBuilding.address, " ")).where(ParcelBuilding.parcel_id == Parcel.id)
                     .correlate(Parcel).scalar_subquery())
    hay = _folded(func.concat_ws(" ", Parcel.address, building_addr, Parcel.municipality, Parcel.canton, Parcel.number))
    words = and_(*[_has_word(hay, w) for w in query.text.replace(",", " ").split()])
    if query.number:
        parcel_no = Parcel.number == query.number
        if query.place:
            parcel_no = and_(parcel_no, _folded(Parcel.municipality).like(_word(query.place)))
        if query.canton:
            parcel_no = and_(parcel_no, Parcel.canton == query.canton)
        return or_(parcel_no, words)
    return words


def search_query(p: Principal, query: Query, f: Filters):
    stmt = select(Parcel)
    if (m := _match(query)) is not None:
        stmt = stmt.where(m)
    if f.kanton:
        stmt = stmt.where(Parcel.canton.in_([k.upper() for k in f.kanton]))
    if f.gemeinde:
        stmt = stmt.where(Parcel.municipality.in_(f.gemeinde))
    if f.zone:
        stmt = stmt.where(Parcel.zone.in_(f.zone))
    lo, hi = f.flaeche
    if lo is not None:
        stmt = stmt.where(Parcel.area_m2 >= lo)
    if hi is not None:
        stmt = stmt.where(Parcel.area_m2 <= hi)
    lo, hi = f.baujahr
    if lo is not None or hi is not None:
        cond = [ParcelBuilding.parcel_id == Parcel.id]
        if lo is not None:
            cond.append(ParcelBuilding.year >= lo)
        if hi is not None:
            cond.append(ParcelBuilding.year <= hi)
        stmt = stmt.where(exists().where(*cond))
    if f.projekt == "mit":
        stmt = stmt.where(Parcel.egrid.in_(visible_project_egrids(p)))
    elif f.projekt == "ohne":
        stmt = stmt.where(Parcel.egrid.not_in(visible_project_egrids(p)))
    return stmt


def same_place(a: str | None, b: str | None) -> bool:
    """The same municipality, however it is written: 'Küssnacht (SZ)' = 'kuessnacht', 'Biel/Bienne' = 'Biel'."""
    def names(x: str | None) -> set[str]:
        full = fold(split_canton(x)[0] or "").lower()
        return {full, *full.split("/")} - {""}
    return bool(names(a) & names(b))


def is_stored(query: Query, items: list[dict]) -> bool:
    """Whether the rows found in the register settle a search with a number: exactly this parcel ("Ingenbohl 877") or
    this street address ("Lindenstrasse 12"). A number without a municipality exists all over Switzerland, so a stored
    parcel never settles it."""
    if not query.place:
        return False
    return any((x["number"] == query.number and same_place(x["municipality"], query.place))
               or fold(query.place).lower() in fold(x["address"] or "").lower() for x in items)


def projects_by_egrid(s: Session, p: Principal, egrids: list[str]) -> dict[str, Project]:
    """The newest visible project on each parcel (a person never learns about member-only projects they're not in)."""
    if not egrids:
        return {}
    out: dict[str, Project] = {}
    for x in s.scalars(proj.visible_query(p).where(Project.egrid.in_(egrids)).order_by(Project.number.desc())):
        out.setdefault(x.egrid, x)
    return out


def label(x: Parcel) -> str:
    return f"{x.municipality} {x.number}"


def _latlon(x: Parcel) -> dict:
    if x.e is None or x.n is None:
        return {"lat": None, "lon": None}
    lat, lon = lv95_to_wgs84(x.e, x.n)
    return {"lat": lat, "lon": lon}


def row(x: Parcel, year: int | None, project: Project | None) -> dict:
    return {"id": str(x.id), "egrid": x.egrid, "canton": x.canton, "municipality": x.municipality, "number": x.number,
            "label": label(x), "address": x.address, "zone": x.zone, "area_m2": x.area_m2, "year": year,
            "e": x.e, "n": x.n, **_latlon(x),
            "project": {"id": str(project.id), "number": project.number, "name": project.name} if project else None}


def search(s: Session, p: Principal, query: Query, f: Filters, limit: int = 50, offset: int = 0) -> dict:
    stmt = search_query(p, query, f)
    total = s.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    year = oldest_year()
    rows = s.execute(stmt.add_columns(year).order_by(Parcel.canton, Parcel.municipality, func.length(Parcel.number),
                                                     Parcel.number)
                     .limit(min(limit, PAGE_MAX)).offset(offset)).all()
    projects = projects_by_egrid(s, p, [x.egrid for x, _ in rows])
    return {"total": total, "items": [row(x, y, projects.get(x.egrid)) for x, y in rows]}


def options(s: Session, p: Principal) -> dict:
    """What the filter menus offer, with counts. Every canton is offered: one without a stored parcel can still narrow
    an online search for a parcel number."""
    stored = dict(s.execute(select(Parcel.canton, func.count()).group_by(Parcel.canton)).all())
    places = s.execute(select(Parcel.canton, Parcel.municipality, func.count())
                       .group_by(Parcel.canton, Parcel.municipality).order_by(Parcel.municipality)).all()
    zones = s.execute(select(Parcel.zone, func.count()).where(Parcel.zone.is_not(None))
                      .group_by(Parcel.zone).order_by(Parcel.zone)).all()
    return {"cantons": [{"value": c, "count": n} for c, n in {**dict.fromkeys(CANTONS, 0), **stored}.items()],
            "municipalities": [{"value": m, "canton": c, "count": n} for c, m, n in places],
            "zones": [{"value": z, "count": n} for z, n in zones]}


# --- one parcel ---------------------------------------------------------------------------------------------------------

@cache
def grundbuch_links() -> dict[str, dict]:
    raw = resources.files("dossra.data").joinpath("grundbuch_links.json").read_text(encoding="utf-8")
    return {k: v for k, v in json.loads(raw).items() if not k.startswith("_")}


EXTRACT_WORDS = ("grundbuchauszug", "grundbuch-auszug", "grundbuch_auszug", "gb-auszug", "gb_auszug")


def filed_extracts(s: Session, p: Principal, projects: list[Project], limit: int = 10) -> list[dict]:
    """Land-register extracts already filed in the projects' folders, only those this person may open on the NAS."""
    if not projects:
        return []
    folders = s.scalars(select(ProjectFolder).where(ProjectFolder.project_id.in_([x.id for x in projects]))).all()
    if not folders:
        return []
    under = or_(*[and_(Document.source_id == f.source_id,
                       or_(Document.rel_path.like(proj.like_under(f.path_prefix), escape="\\"),
                           Document.rel_path == f.path_prefix.strip("/"))) for f in folders])
    named = or_(*[func.lower(Document.name).like(f"%{w}%") for w in EXTRACT_WORDS])
    docs = s.scalars(select(Document).where(under, named, Document.groups.overlap(list(p.nas_groups) + [EVERYONE]))
                     .order_by(Document.mtime.desc()).limit(limit))
    return [{"id": str(d.id), "name": d.name, "path": d.rel_path, "mtime": d.mtime.isoformat() if d.mtime else None}
            for d in docs]


def detail(s: Session, p: Principal, x: Parcel) -> dict:
    buildings = s.scalars(select(ParcelBuilding).where(ParcelBuilding.parcel_id == x.id)
                          .order_by(ParcelBuilding.year.nulls_last(), ParcelBuilding.egid)).all()
    projects = list(s.scalars(proj.visible_query(p).where(Project.egrid == x.egrid).order_by(Project.number.desc())))
    years = [b.year for b in buildings if b.year]
    link = grundbuch_links().get(x.canton)
    return {
        **row(x, min(years) if years else None, projects[0] if projects else None),
        "bfs_nr": x.bfs_nr, "zone_text": x.zone_text, "noise_level": x.noise_level, "oereb_note": x.oereb_note,
        "source": x.source, "fetched_at": x.fetched_at.isoformat() if x.fetched_at else None,
        "buildings": [{"egid": b.egid, "address": b.address, "year": b.year, "dwellings": b.dwellings,
                       "category": gwr.label(gwr.CATEGORY, b.category), "heating": gwr.label(gwr.ENERGY, b.heating)}
                      for b in buildings],
        "projects": [{"id": str(y.id), "number": y.number, "name": y.name, "status": y.status} for y in projects],
        "grundbuch": {
            "blatt": f"{x.municipality} GB {x.number}",
            "owner_lookup": {"label": link["label"], "url": link["url"], "note": link.get("note")} if link else None,
            "extracts": filed_extracts(s, p, projects),
        },
    }


# --- writing the register (from lookups or demo data) ------------------------------------------------------------------

PARCEL_FIELDS = ("canton", "municipality", "bfs_nr", "number", "address", "area_m2", "zone", "zone_text", "noise_level",
                 "oereb_note", "e", "n", "source")
BUILDING_FIELDS = ("address", "year", "dwellings", "category", "heating")
# Owner data must never land here, whatever a source sends along.
FORBIDDEN = {"owner", "owners", "eigentuemer", "eigentümer", "eigentum", "name_owner"}


def upsert(s: Session, data: dict[str, Any], fetched_at: datetime | None = None) -> Parcel:
    """Insert or update one parcel and its buildings by E-GRID. ``data`` has the Parcel fields plus ``buildings``.

    Safe when two people look the same parcel up at once: ON CONFLICT DO UPDATE locks the parcel's row until the
    transaction ends, so the second one waits and then updates what the first one stored."""
    if FORBIDDEN & {k.lower() for k in data}:
        raise ValueError("Eigentümerdaten werden nicht gespeichert.")
    egrid = str(data["egrid"]).upper()
    values = {k: data[k] for k in PARCEL_FIELDS if data.get(k) is not None}
    if "canton" in values:
        values["canton"] = values["canton"].upper()
    values["fetched_at"] = fetched_at or datetime.now(UTC)
    s.execute(insert(Parcel).values(**{"canton": "", "egrid": egrid, **values})
              .on_conflict_do_update(index_elements=["egrid"], set_=values))
    x = s.scalars(select(Parcel).where(Parcel.egrid == egrid).execution_options(populate_existing=True)).one()
    if "buildings" in data:
        seen = set()
        old = {b.egid: b for b in s.scalars(select(ParcelBuilding).where(ParcelBuilding.parcel_id == x.id))}
        for b in data["buildings"] or []:
            egid = int(b["egid"])
            if egid in seen:
                continue  # a source may list a building once per entrance
            seen.add(egid)
            y = old.get(egid) or ParcelBuilding(parcel_id=x.id, egid=egid)
            for k in BUILDING_FIELDS:
                if k in b:
                    setattr(y, k, b[k])
            s.add(y)
        for egid, y in old.items():
            if egid not in seen:
                s.delete(y)
        s.flush()
    return x


def add_register(s: Session, p: Principal, items: list[dict]) -> list[dict]:
    """Add what the register knows (id, zone, our project) to parcels just read for the map (parcels_online)."""
    egrids = [x["egrid"] for x in items]
    known = {x.egrid: x for x in s.scalars(select(Parcel).where(Parcel.egrid.in_(egrids)))}
    projects = projects_by_egrid(s, p, egrids)
    for item in items:
        x, project = known.get(item["egrid"]), projects.get(item["egrid"])
        item["id"] = str(x.id) if x else None
        item["zone"] = x.zone if x else None
        item["project"] = ({"id": str(project.id), "number": project.number, "name": project.name}
                           if project else None)
    return items


def _number_key(number: str) -> tuple[int, str]:
    digits = re.sub(r"\D", "", number)
    return int(digits or 0), number


def place_rows(s: Session, p: Principal, query: Query, f: Filters, items: list[dict]) -> list[dict]:
    """Parcels of a place (parcels_online.parcels_of_place) as list rows, with the same filters as the register, without
    those the register search already lists. ``id`` is None until someone opens the parcel, which stores it. The zone is
    only known for stored parcels."""
    listed = set(s.scalars(search_query(p, query, f).with_only_columns(Parcel.egrid)))
    rows = add_register(s, p, [{k: v for k, v in x.items() if k != "outline"} for x in items if x["egrid"] not in listed])

    def between(value: int | None, limits: tuple[int | None, int | None]) -> bool:
        lo, hi = limits
        if lo is None and hi is None:
            return True
        return value is not None and (lo is None or value >= lo) and (hi is None or value <= hi)

    rows = [x for x in rows
            if (not f.kanton or x["canton"] in [k.upper() for k in f.kanton])
            and (not f.gemeinde or any(same_place(x["municipality"], g) for g in f.gemeinde))
            and (not f.zone or x["zone"] in f.zone)
            and between(x["area_m2"], f.flaeche) and between(x["year"], f.baujahr)
            and (f.projekt is None or (f.projekt == "mit") == (x["project"] is not None))]
    for x in rows:
        x["lat"], x["lon"] = lv95_to_wgs84(x["e"], x["n"])
    return sorted(rows, key=lambda x: (x["municipality"] or "", _number_key(x["number"])))


def needs_refresh(x: Parcel) -> bool:
    return x.fetched_at is None or datetime.now(UTC) - x.fetched_at > REFRESH_AFTER


def load_demo(s: Session, items: list[dict]) -> int:
    for item in items:
        upsert(s, item)
    return len(items)


# --- Excel ----------------------------------------------------------------------------------------------------------------

EXPORT_COLUMNS = ["Parzelle", "Gemeinde", "Kanton", "E-GRID", "Adresse", "Zone", "Fläche m²", "Baujahr", "Gebäude (EGID)",
                  "Unser Projekt", "Quelle", "Stand"]


def export_xlsx(s: Session, p: Principal, query: Query, f: Filters, extra: list[dict] | None = None,
                extra_source: str = "") -> bytes:
    """The register rows that match, then ``extra`` (place_rows)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    stmt = search_query(p, query, f).add_columns(oldest_year())
    rows = s.execute(stmt.order_by(Parcel.canton, Parcel.municipality, Parcel.number).limit(EXPORT_MAX)).all()
    projects = projects_by_egrid(s, p, [x.egrid for x, _ in rows])
    egids: dict[uuid.UUID, list[str]] = {}
    if rows:
        for pid, egid in s.execute(select(ParcelBuilding.parcel_id, ParcelBuilding.egid)
                                   .where(ParcelBuilding.parcel_id.in_([x.id for x, _ in rows]))):
            egids.setdefault(pid, []).append(str(egid))

    wb = Workbook()
    ws = wb.active
    ws.title = "Grundstücke"
    ws.append(EXPORT_COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for x, year in rows:
        pr = projects.get(x.egrid)
        ws.append([x.number, x.municipality, x.canton, x.egrid, x.address, x.zone, x.area_m2, year,
                   ", ".join(egids.get(x.id, [])), f"{pr.number} {pr.name}" if pr else None, x.source,
                   x.fetched_at.date().isoformat() if x.fetched_at else None])
    for x in extra or []:
        ws.append([x["number"], x["municipality"], x["canton"], x["egrid"], x["address"], x["zone"], x["area_m2"], x["year"],
                   None, f"{x['project']['number']} {x['project']['name']}" if x["project"] else None, extra_source,
                   datetime.now(UTC).date().isoformat()])
    for col, width in zip("ABCDEFGHIJKL", (10, 16, 7, 17, 28, 8, 10, 9, 22, 28, 40, 11), strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    info = wb.create_sheet("Quellen")
    for line in ("Öffentliche Daten: amtliche Vermessung und Gebäude- und Wohnungsregister (GWR, öffentlich zugängliche "
                 "Merkmale) über geo.admin.ch, Bauzonen und ÖREB-Kataster der Kantone. Quelle je Zeile in Spalte 'Quelle'.",
                 "Keine Eigentümerdaten: Eigentümer erfragt man beim Grundbuchamt des Kantons.",
                 "Recherchehilfe, keine verbindliche Auskunft. Verbindlich sind Grundbuch und ÖREB-Auszug.",
                 f"Exportiert am {datetime.now(UTC).astimezone().strftime('%d.%m.%Y %H:%M')}, "
                 f"{len(rows) + len(extra or [])} Grundstücke."):
        info.append([line])
    info.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
