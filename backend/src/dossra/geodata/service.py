"""On/off for data modules and parts, the fetch jobs, and the search over fetched entries.

Rules (board "Idee 17"):

- A part is on when it and its module are on. No ``data_setting`` row = the catalogue's default.
- Off = not queried and nothing stored: switching a part (or its module) off deletes its entries.
- Switching a feed or site part on fetches it right away; ``daten.fetch_all`` fetches every feed part daily,
  ``daten.fetch_sites`` every site part weekly (what lies at each project's address changes slowly).
- Site hits belong to a project: search shows them only to people who may see that project.
- Parts with ``own_search`` get their own result group in search and a value in the "Art" filter.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote

from sqlalchemy import String, cast, delete, func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core import jobs
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.db import session_scope
from ..core.jobs import JobContext, PermanentJobError
from ..core.models import DataItem, DataSetting, ParcelCheck, Project
from ..modules import licence
from ..modules import projects as proj
from . import catalog, sites
from .catalog import MODULE_BY_KEY, MODULE_OF, MODULES, PARTS, Part
from .fetchers import FETCHERS, NOTES, REPLACE, FetchError

# Every part that a job fetches: feeds (regular lists) and site checks (per project).
FETCHED = set(FETCHERS) | set(sites.CHECKS)

# Entries older than this (by publication date) are removed after each fetch.
KEEP_DAYS = 365


def settings(s: Session) -> dict[str, DataSetting]:
    return {x.key: x for x in s.scalars(select(DataSetting))}


def checker(s: Session, rows: dict[str, DataSetting] | None = None) -> Callable[[str], bool]:
    """``is_enabled`` for many keys: reads the switches and the licence once. The function it returns needs no
    session, so a job can use it while it waits for a source."""
    rows = settings(s) if rows is None else rows
    switches = {k: r.enabled for k, r in rows.items()}
    licensed = licence.licensed_cantons(s)  # None = every canton

    def on(key: str) -> bool:
        canton = catalog.canton_of(key)
        if canton is not None and licensed is not None and canton not in licensed:
            return False  # the licence decides first: no switch can turn an unlicensed canton on
        module = MODULE_BY_KEY.get(key.split(".", 1)[0])
        if module is None:  # a canton without a module yet ("zh", "zh.grundstuecke") follows the canton's switch
            return canton is not None and switches.get(canton.lower(), True)
        keys = [module.key] if key == module.key else [module.key, key]
        return all(catalog.known(k) and switches.get(k, catalog.default_on(k)) for k in keys)

    return on


def is_enabled(s: Session, key: str, rows: dict[str, DataSetting] | None = None) -> bool:
    """True if this module or canton, or this part and its module, are switched on, and the licence covers the
    canton. Unknown keys are off."""
    return checker(s, rows)(key)


def enabled_cantons(s: Session, rows: dict[str, DataSetting] | None = None) -> list[str]:
    on = checker(s, rows)
    return [m.canton for m in MODULES if m.canton and on(m.key)]


def searchable_parts(s: Session) -> list[Part]:
    """Parts that are on and have their own result group (feed or link). The "Art" filter offers these."""
    on = checker(s)
    return [p for p in PARTS.values() if p.own_search and p.mode in ("feed", "site", "link") and on(p.key)]


def set_enabled(s: Session, key: str, enabled: bool, actor_id: uuid.UUID | None) -> None:
    """Switch a module or part. Parts that end up off lose their entries; feed parts that end up on are fetched."""
    if not catalog.known(key):
        raise KeyError(key)
    before = settings(s)
    if key in MODULE_BY_KEY:
        affected = list(MODULE_BY_KEY[key].parts)
    else:
        affected = [PARTS[key]] if key in PARTS else []  # a canton without a module has no parts
    on = checker(s, before)
    was_on = {p.key: on(p.key) for p in affected}
    row = before.get(key)
    if row is None:
        row = DataSetting(key=key, enabled=enabled)
        s.add(row)
    row.enabled = enabled
    row.updated_by = actor_id
    s.flush()
    on = checker(s)
    for p in affected:
        now_on = on(p.key)
        if was_on[p.key] and not now_on:
            s.execute(delete(DataItem).where(DataItem.part_key == p.key))
            s.execute(delete(ParcelCheck).where(ParcelCheck.part_key == p.key))
        elif now_on and p.key in FETCHED:
            jobs.enqueue(s, kind="daten.fetch", payload={"part": p.key}, dedupe_key=p.key,
                         actor_id=str(actor_id) if actor_id else None)
    # A canton switched on or off changes what the feeds ask for.
    if key in MODULE_BY_KEY and MODULE_BY_KEY[key].canton:
        for p in PARTS.values():
            if p.mode == "feed" and on(p.key):
                jobs.enqueue(s, kind="daten.fetch", payload={"part": p.key}, dedupe_key=p.key)


def item_counts(s: Session) -> dict[str, int]:
    return dict(s.execute(select(DataItem.part_key, func.count()).group_by(DataItem.part_key)).all())


# --- jobs --------------------------------------------------------------------------------------------------------------


def _record(key: str, ok: bool, status: str) -> None:
    with session_scope() as s:
        row = s.get(DataSetting, key)
        if row is None:
            row = DataSetting(key=key, enabled=catalog.default_on(key))
            s.add(row)
        row.last_run_at = datetime.now(UTC)
        row.last_ok = ok
        row.last_status = status[:300]


def store(s: Session, key: str, entries: list, *, replace: bool = False) -> int:
    """Insert or update entries of one part; returns how many there are now. ``replace``: entries not in this run are
    removed (site parts: every run sees all projects)."""
    for e in entries:
        values = {"title": e.title[:1000], "summary": e.summary, "kind": (e.kind or None) and e.kind[:100],
                  "published": e.published, "place": e.place and e.place[:200], "canton": e.canton and e.canton[:2],
                  "url": e.url, "data": e.data, "fetched_at": func.now()}
        s.execute(insert(DataItem).values(id=uuid.uuid4(), part_key=key, external_id=e.external_id[:200], **values)
                  .on_conflict_do_update(constraint="uq_data_item_part_external", set_=values))
    if replace:
        keep = [e.external_id[:200] for e in entries]
        s.execute(delete(DataItem).where(DataItem.part_key == key, DataItem.external_id.not_in(keep)))
    s.execute(delete(DataItem).where(DataItem.part_key == key,
                                     DataItem.published < func.current_date() - KEEP_DAYS))
    return s.scalar(select(func.count()).select_from(DataItem).where(DataItem.part_key == key)) or 0


@jobs.handler("daten.fetch")
def fetch_part(ctx: JobContext) -> dict:
    key = ctx.payload.get("part")
    if key not in FETCHED:
        raise PermanentJobError(f"Kein Abruf für {key!r}.")
    with session_scope() as s:
        if not is_enabled(s, key):
            return {"skipped": "ausgeschaltet"}
        cantons = enabled_cantons(s)
        projects = project_rows(s) if key in sites.CHECKS else []
    if not get_settings().outbound_enabled:
        _record(key, False, "Externe Abfragen sind ausgeschaltet (DOSSRA_OUTBOUND_ENABLED).")
        return {"skipped": "outbound off"}
    try:
        if key in sites.CHECKS:
            entries, status = check_sites(key, projects)
        else:
            entries = FETCHERS[key](cantons)
            status = f"{len(entries)} abgerufen"
    except FetchError as exc:
        _record(key, False, str(exc))
        raise PermanentJobError(str(exc)) from exc
    with session_scope() as s:
        if not is_enabled(s, key):  # switched off while we were fetching: store nothing
            return {"skipped": "ausgeschaltet"}
        total = store(s, key, entries, replace=key in sites.CHECKS or key in REPLACE)
    _record(key, True, f"{status}, {total} gespeichert")
    return {"fetched": len(entries), "stored": total}


def project_rows(s: Session) -> list[dict]:
    """Projects that have a place to look at (address or EGRID), archived ones left out."""
    rows = s.scalars(select(Project).where(Project.status != "archiviert").order_by(Project.number))
    return [{"id": str(p.id), "number": p.number, "name": p.name, "address": p.address,
             "municipality": p.municipality, "egrid": p.egrid, "canton": p.canton}
            for p in rows if (p.address and p.address.strip()) or (p.egrid and p.egrid.strip())]


def check_sites(key: str, projects: list[dict], client=None, pause=None) -> tuple[list, str]:
    """Locate each project once, then run the part's check. Returns the hits and a status line for the page."""
    own = client is None
    c = client or sites.client()
    try:
        places: list[sites.Place] = []
        unknown = 0
        for p in projects:
            found = sites.locate(c, address=p["address"], municipality=p["municipality"], egrid=p["egrid"],
                                 canton=p["canton"])
            if found is None:
                unknown += 1
                continue
            e, n, kt = found
            places.append(sites.Place(p["id"], p["number"], p["name"], e, n, kt))
        entries, failed = sites.run(sites.CHECKS[key], places, c, *([pause] if pause else []))
    finally:
        if own:
            c.close()
    status = f"{len(places)} Projekte geprüft, {len(entries)} Treffer"
    if unknown:
        status += f", {unknown} Adressen nicht gefunden"
    if failed:
        status += f", {failed} nicht erreichbar"
    return entries, status


@jobs.handler("daten.fetch_all")
def fetch_all(ctx: JobContext) -> dict:
    with session_scope() as s:
        on = checker(s)
        keys = [k for k in FETCHERS if on(k)]
        for k in keys:
            jobs.enqueue(s, kind="daten.fetch", payload={"part": k}, dedupe_key=k)
    return {"parts": keys}


@jobs.handler("daten.fetch_sites")
def fetch_sites(ctx: JobContext) -> dict:
    with session_scope() as s:
        rows = settings(s)
        keys = [k for k in sites.CHECKS if is_enabled(s, k, rows)]
        for k in keys:
            jobs.enqueue(s, kind="daten.fetch", payload={"part": k}, dedupe_key=k)
    return {"parts": keys}


# --- search -------------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r'"[^"]*"|\S+')
_AND = {"UND", "AND", "&&"}
_OR = {"ODER", "OR", "||"}
_NOT = {"NICHT", "NOT"}


def web_query(q: str) -> str | None:
    """Dossra's search language -> Postgres websearch syntax ("phrase", or, -word). Fields, brackets, * and ~ are
    dropped. None when nothing is left to search for; "" for "*" (everything)."""
    if q.strip() == "*":
        return ""
    out: list[str] = []
    negate = False
    for tok in _TOKEN.findall(q):
        if tok in _AND:
            continue
        if tok in _OR:
            out.append("or")
            continue
        if tok in _NOT:
            negate = True
            continue
        if tok.startswith('"'):
            word = tok if len(tok) > 2 else ""
        else:
            word = tok.strip("()")
            neg = word.startswith("-")
            word = re.sub(r"^[a-zäöü]+:", "", word.lstrip("-"))
            word = re.sub(r"~\d*$", "", word).rstrip("*")
            negate = negate or neg
        if word:
            out.append(("-" if negate else "") + word)
        negate = False
    while out and out[0] == "or":
        out.pop(0)
    while out and out[-1] == "or":
        out.pop()
    return " ".join(out) or None


def search(s: Session, q: str, art: list[str] | None = None, limit: int = 5,
           p: Principal | None = None) -> list[dict]:
    """One group per searchable part that is on (only those in ``art`` when given). Site hits are shown only for
    projects that ``p`` may see (none without ``p``)."""
    wq = web_query(q)
    groups: list[dict] = []
    for part in searchable_parts(s):
        if art and part.key not in art:
            continue
        group = {"key": part.key, "name": part.name, "module": MODULE_OF[part.key].name, "source": part.source,
                 "access": {"key": part.access.key, "label": part.access.label, "icon": part.access.icon},
                 "mode": part.mode, "note": NOTES.get(part.key) or sites.NOTES.get(part.key), "total": 0, "items": [],
                 "link": None}
        if part.mode == "link":
            if wq is None or not q.strip() or q.strip() == "*":
                continue
            plain = " ".join(w for w in wq.split() if w != "or" and not w.startswith("-")).replace('"', "")
            target = part.link_url.replace("{q}", quote(plain)) if part.link_url else None
            group["link"] = {"label": part.link_label, "url": target, "external": bool(target and target.startswith("http"))}
            groups.append(group)
            continue
        if wq is None:
            continue
        base = select(DataItem).where(DataItem.part_key == part.key)
        if part.mode == "site":
            if p is None:
                continue
            visible = proj.visible_query(p).with_only_columns(cast(Project.id, String))
            base = base.where(DataItem.data["project_id"].astext.in_(visible))
        order = [DataItem.published.desc().nulls_last()]
        if wq:
            doc = func.to_tsvector(literal_column("'german'::regconfig"), func.concat_ws(
                " ", DataItem.title, DataItem.summary, DataItem.place, DataItem.kind, DataItem.canton))
            tsq = func.websearch_to_tsquery(literal_column("'german'::regconfig"), wq)
            base = base.where(doc.op("@@")(tsq))
            order = [func.ts_rank(doc, tsq).desc(), *order]
        total = s.scalar(select(func.count()).select_from(base.subquery())) or 0
        if not total:
            continue
        items = s.scalars(base.order_by(*order).limit(limit))
        group["total"] = total
        group["items"] = [{"id": str(x.id), "title": x.title, "summary": x.summary, "kind": x.kind,
                           "published": x.published.isoformat() if x.published else None, "place": x.place,
                           "canton": x.canton, "url": x.url,
                           "project": ({"id": x.data["project_id"], "number": x.data.get("project_number")}
                                       if part.mode == "site" and x.data.get("project_id") else None)}
                          for x in items]
        groups.append(group)
    return groups
