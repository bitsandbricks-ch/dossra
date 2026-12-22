"""The building-data modules on a parcel's page (/grundstuecke/<id>): what each public source says about this parcel.

Two kinds of data part (geodata/catalog.py):

- Site checks (``geodata/sites.CHECKS``: inventories, hazards, ...): asked once for the parcel's point by the job
  ``parcel.checks`` and kept per parcel in ``parcel_check``. Opening the page starts the job when an answer is missing
  or older than ``REFRESH_AFTER``. geodienste.ch allows 10 requests a minute, so this never runs inside a page request.
- Feeds (``geodata/fetchers.FETCHERS``: tenders, building applications): already in ``data_item`` from the daily job.
  Building applications are narrowed to the municipality, tenders to the canton.

A part that is switched off is not asked and not shown; one that has no reader yet says so. To show another part here,
add its key to ``SECTIONS``.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ..core import jobs
from ..core.config import get_settings
from ..core.db import session_scope
from ..core.jobs import JobContext, PermanentJobError
from ..core.models import DataItem, Job, Parcel, ParcelCheck
from ..geodata import catalog, fetchers, service, sites

log = logging.getLogger("dossra.parcel_data")

# Section on the page (web: MODULES in parcels/cards.tsx) -> data parts shown in it.
SECTIONS: dict[str, tuple[str, ...]] = {
    "baugesuche": ("ch.baugesuche",),
    "ausschreibungen": ("ch.ausschreibungen",),
    "inventare": ("ch.inventare", *(k for k in sites.CHECKS if k.endswith(".denkmal"))),
    "gefahren": ("ch.gefahren", "ch.altlasten", "ch.laerm", *(k for k in sites.CHECKS if k.endswith(".umwelt"))),
    "zonen": ("ch.nutzungsplanung",),
}
REFRESH_AFTER = timedelta(days=30)
RETRY_AFTER = timedelta(hours=1)  # a source that did not answer
FEED_LIMIT = 10


def _covers(key: str, x: Parcel) -> bool:
    """A canton's own part ("sz.denkmal") is only for parcels in that canton."""
    module = catalog.MODULE_OF.get(key)
    return module is None or module.canton is None or module.canton == x.canton


def _checks_on(s: Session, x: Parcel) -> list[str]:
    on = service.checker(s)
    return [k for keys in SECTIONS.values() for k in keys if k in sites.CHECKS and _covers(k, x) and on(k)]


def _due(row: ParcelCheck | None) -> bool:
    if row is None:
        return True
    return datetime.now(UTC) - row.fetched_at > (RETRY_AFTER if row.error else REFRESH_AFTER)


def request(s: Session, x: Parcel, *, force: bool = False, actor_id: str | None = None) -> None:
    """Start the job for this parcel's site checks if one is missing or old (or ``force``)."""
    if not get_settings().outbound_enabled or x.e is None or x.n is None:
        return
    rows = {r.part_key: r for r in s.scalars(select(ParcelCheck).where(ParcelCheck.parcel_id == x.id))}
    due = [k for k in _checks_on(s, x) if force or _due(rows.get(k))]
    if due:
        jobs.enqueue(s, kind="parcel.checks", payload={"parcel_id": str(x.id), "parts": due}, dedupe_key=str(x.id),
                     actor_id=actor_id)


@jobs.handler("parcel.checks")
def check_job(ctx: JobContext, pause: sites.Pause = time.sleep) -> dict:
    if not get_settings().outbound_enabled:
        raise PermanentJobError("Externe Abfragen sind ausgeschaltet (DOSSRA_OUTBOUND_ENABLED=false).")
    pid = uuid.UUID(ctx.payload["parcel_id"])
    with session_scope() as s:
        x = s.get(Parcel, pid)
        if x is None:
            raise PermanentJobError("Grundstück gelöscht")
        place = sites.Place(str(x.id), x.number, x.municipality, x.e, x.n, x.canton)
        on = _checks_on(s, x)
    result = {}
    with sites.client() as c:
        for key in ctx.payload["parts"]:
            if key not in on:
                continue
            items, error = [], None
            try:
                items = [{"title": h.title, "summary": h.summary, "kind": h.kind, "url": h.url}
                         for h in sites.CHECKS[key](c, place, pause)]
            except fetchers.FetchError as exc:
                error = str(exc)
            except Exception:  # one source with an unexpected answer must not hide the others
                log.exception("%s: Antwort nicht lesbar", key)
                error = "Die Antwort der Quelle ist nicht lesbar."
            with session_scope() as s:  # one by one: the page fills while the job runs
                row = s.get(ParcelCheck, (pid, key))
                if row is None:
                    row = ParcelCheck(parcel_id=pid, part_key=key, items=items)
                    s.add(row)
                elif error is None:
                    row.items = items  # a failed refresh keeps the last answer
                row.error, row.fetched_at = error, datetime.now(UTC)
            result[key] = error or len(items)
    return result


def running(s: Session, x: Parcel) -> bool:
    return bool(s.scalar(select(func.count()).select_from(Job).where(
        Job.kind == "parcel.checks", Job.dedupe_key == str(x.id), Job.status.in_(("queued", "running")))))


def _feed(s: Session, key: str, x: Parcel) -> dict:
    """Stored feed entries for this parcel: building applications of its municipality (its own address first),
    tenders of its canton."""
    q = select(DataItem).where(DataItem.part_key == key, DataItem.canton == x.canton)
    order = [DataItem.published.desc().nulls_last()]
    scope = f"Kanton {x.canton}"
    if key == "ch.baugesuche":
        scope = f"Gemeinde {x.municipality}"
        q = q.where(or_(DataItem.data["municipalityId"].astext == str(x.bfs_nr),
                        DataItem.title.icontains(x.municipality, autoescape=True)))
        if x.address:
            order.insert(0, case((DataItem.title.icontains(x.address, autoescape=True), 0), else_=1))
    total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = [{"title": d.title, "summary": d.summary, "kind": d.kind, "url": d.url,
              "published": d.published.isoformat() if d.published else None}
             for d in s.scalars(q.order_by(*order).limit(FEED_LIMIT))]
    return {"items": items, "total": total, "scope": scope}


def sections(s: Session, x: Parcel) -> list[dict]:
    """What the page shows. A part's ``status``: ``da`` (items may be empty: nothing found), ``laeuft``, ``fehler``,
    ``aus`` (switched off), ``kanton_aus`` (the feed is not read for this canton), ``fehlt`` (no reader yet)."""
    settings = service.settings(s)
    cantons = service.enabled_cantons(s, settings)
    on = service.checker(s, settings)
    checks = {r.part_key: r for r in s.scalars(select(ParcelCheck).where(ParcelCheck.parcel_id == x.id))}
    outbound = get_settings().outbound_enabled
    out = []
    for section, keys in SECTIONS.items():
        parts = []
        for key in keys:
            part = catalog.PARTS.get(key)
            if part is None or not _covers(key, x):  # its reader is not part of this version, or another canton
                continue
            d = {"key": key, "name": part.name, "source": part.source, "status": "da", "error": None, "items": [],
                 "total": 0, "scope": None, "note": None, "fetched_at": None}
            parts.append(d)
            if key not in service.FETCHED:
                d["status"] = "fehlt"
            elif not on(key):
                d["status"] = "aus"
            elif key in sites.CHECKS:
                # The notes are written for project addresses; here the point is the parcel's.
                d["note"] = sites.NOTES.get(key, "").replace("die Adresse des Projekts", "ein Punkt auf dem Grundstück")
                row = checks.get(key)
                if row is None:
                    d["status"] = "laeuft" if outbound and x.e is not None and x.n is not None else "fehler"
                    d["error"] = None if d["status"] == "laeuft" else "Externe Abfragen sind ausgeschaltet."
                    if outbound and d["status"] == "fehler":
                        d["error"] = "Für dieses Grundstück ist kein Punkt bekannt."
                else:
                    d.update(items=row.items, total=len(row.items), error=row.error,
                             status="fehler" if row.error else "da", fetched_at=row.fetched_at.isoformat())
                    gap = sites.not_read(key, x.canton)
                    if gap:  # say so instead of "nothing found"
                        d["note"] = f"{gap} {d['note']}"
                        if d["status"] == "da" and not row.items:
                            d["status"] = "kanton_aus"
            else:
                d["note"] = fetchers.NOTES.get(key)
                if x.canton not in cantons or (key == "ch.baugesuche" and x.canton not in fetchers.AMTSBLATT_CANTONS):
                    d["status"] = "kanton_aus"
                    continue
                run = settings.get(key)
                if run is None or run.last_run_at is None:  # never read: do it now, not at the next daily run
                    d["status"] = "laeuft" if outbound else "fehler"
                    d["error"] = None if outbound else "Externe Abfragen sind ausgeschaltet."
                    if outbound:
                        jobs.enqueue(s, kind="daten.fetch", payload={"part": key}, dedupe_key=key)
                    continue
                d.update(_feed(s, key, x), fetched_at=run.last_run_at.isoformat())
                if not run.last_ok:
                    d.update(status="fehler", error=run.last_status)
        out.append({"key": section, "parts": parts})
    return out
