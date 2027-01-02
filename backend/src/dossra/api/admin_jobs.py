"""Admin API for the Aufgaben page (/admin/aufgaben): jobs now and in the past, one job with its steps and log.

The page shows a job by its ``state``, which says more than the stored status:

- ``running``; ``waiting``; ``waiting_same`` (the same work runs, this is its follow-up); ``waiting_rebuild`` (an
  index job held back while the search index is rebuilt); ``retry`` (a failed attempt, the next one at ``run_after``)
- ``succeeded``; ``succeeded_hints`` (the handler logged warnings); ``dead``; ``cancelled``; ``merged``

``stand`` is one German line about where the job is, ``by`` who started it, ``target`` what it works on.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..core import audit, joblog, jobs
from ..core.auth import Principal
from ..core.models import Job, JobLog, Source, User
from .deps import DB, admin

router = APIRouter(prefix="/api/admin", tags=["admin"])

ACTIVE = ("queued", "running")
RECENT = timedelta(hours=24)  # "Jetzt" also shows jobs that ended in the last day

# Words for result counts, e.g. {"files": 31204, "new": 37} -> "31204 Dateien, 37 neu".
RESULT_WORDS = {
    "files": "Dateien", "new": "neu", "changed": "geändert", "removed": "gelöscht", "regrouped": "Rechte geändert",
    "done": "indexiert", "failed": "mit Fehler", "documents": "Dateien", "norms": "Normen", "checked": "geprüft",
    "alerts": "Meldungen", "jobs": "alte Einträge", "sessions": "Sitzungen", "sources": "Quellen",
    "hashed": "Prüfsummen", "skipped": "übersprungen", "previews": "Vorschauen gelöscht",
}


def result_text(result: dict | None) -> str | None:
    if not result:
        return None
    if isinstance(result.get("skipped"), str):
        return f"Übersprungen: {result['skipped']}"
    counts = [(k, v) for k, v in result.items() if k in RESULT_WORDS and isinstance(v, int) and not isinstance(v, bool)]
    shown = [(k, v) for k, v in counts if v] or counts[:1]  # "23 indexiert", not "23 indexiert, 0 mit Fehler"
    return ", ".join(f"{v:,} {RESULT_WORDS[k]}".replace(",", "'") for k, v in shown) or None


class _Context:
    """What the rows need from other tables, loaded once per request."""

    def __init__(self, s: Session, rows: list[Job]) -> None:
        self.sources = dict(s.execute(select(Source.id, Source.name)).all())
        actor_ids = {uuid.UUID(j.actor_id) for j in rows if j.actor_id and _is_uuid(j.actor_id)}
        self.users = dict(s.execute(select(User.id, User.name).where(User.id.in_(actor_ids))).all()) if actor_ids else {}
        self.running = set(s.execute(select(Job.kind, Job.dedupe_key)
                                     .where(Job.status == "running", Job.dedupe_key.is_not(None))).all())
        self.rebuilding = ("index.rebuild" in {k for k, _ in self.running}
                           or s.scalar(select(Job.id).where(Job.status == "running", Job.kind == "index.rebuild")
                                       .limit(1)) is not None)
        hinted = [j.id for j in rows if j.warnings]
        self.first_warning: dict[uuid.UUID, str] = {}
        if hinted:
            q = (select(JobLog.job_id, JobLog.message)
                 .where(JobLog.job_id.in_(hinted), JobLog.event.is_(None), JobLog.level >= logging.WARNING)
                 .order_by(JobLog.id.desc()))
            self.first_warning = dict(s.execute(q).all())  # newest first: the first warning is set last


def _is_uuid(v: str) -> bool:
    try:
        uuid.UUID(v)
    except ValueError:
        return False
    return True


def state_of(j: Job, c: _Context, now: datetime) -> str:
    if j.status == "queued":
        if j.dedupe_key is not None and (j.kind, j.dedupe_key) in c.running:
            return "waiting_same"
        if j.kind.startswith("index.") and j.kind != "index.rebuild" and c.rebuilding:
            return "waiting_rebuild"
        if j.attempts > 0 and j.run_after > now:
            return "retry"
        return "waiting"
    if j.status == "succeeded" and j.warnings:
        return "succeeded_hints"
    return j.status


def stand_of(j: Job, state: str, c: _Context) -> str | None:
    p = j.progress or {}
    if state == "running":
        current = next((x["name"] for x in reversed(p.get("steps", [])) if x.get("state") == "running"), None)
        return p.get("text") or current
    if state == "waiting_same":
        return "Startet, sobald der laufende Auftrag fertig ist."
    if state == "waiting_rebuild":
        return "Wartet, bis der Suchindex neu aufgebaut ist."
    if state == "retry":
        return f"Versuch {j.attempts} von {j.max_attempts}: {j.last_error}"
    if state == "waiting":
        return j.last_error or "Wartet auf einen freien Platz."  # a deferral says why
    if state == "succeeded_hints":
        # One hint: say it. Several (one line per skipped file): the counts say more than the first file.
        return (c.first_warning.get(j.id) if j.warnings == 1 else None) or result_text(j.result)
    if state == "succeeded":
        return result_text(j.result)
    if state == "merged":
        return "Zusammengelegt mit dem wartenden Auftrag."
    if state == "cancelled":
        return "Abgebrochen."
    return j.last_error


def target_of(j: Job, c: _Context) -> str | None:
    sid = (j.payload or {}).get("source_id")
    if sid:
        try:
            return c.sources.get(uuid.UUID(sid)) or "gelöschte Quelle"
        except ValueError:
            return None
    if j.kind in ("sources.sync_all", "index.rebuild"):
        return "alle Quellen"
    return None


def by_of(j: Job, c: _Context) -> str:
    if j.actor_id and _is_uuid(j.actor_id):
        name = c.users.get(uuid.UUID(j.actor_id))
        if name:
            return name
    payload = j.payload or {}
    return "Zeitplan" if payload.get("schedule_id") and not payload.get("manual") else "automatisch"


def job_row(j: Job, c: _Context, now: datetime) -> dict:
    state = state_of(j, c, now)
    p = j.progress or {}
    return {
        "id": str(j.id), "kind": j.kind, "status": j.status, "state": state, "stand": stand_of(j, state, c),
        "target": target_of(j, c), "source_id": (j.payload or {}).get("source_id"), "by": by_of(j, c),
        "attempts": j.attempts, "max_attempts": j.max_attempts,
        "merged": j.merged, "warnings": j.warnings, "done": p.get("done"), "total": p.get("total"),
        "steps": p.get("steps", []), "created": j.created_at.isoformat(), "run_after": j.run_after.isoformat(),
        "started": j.started_at.isoformat() if j.started_at else None,
        "finished": j.finished_at.isoformat() if j.finished_at else None,
        "error": (j.last_error or "")[:500] or None, "result": j.result,
    }


@router.get("/jobs")
def list_jobs(view: str = "now", status: str | None = None, limit: int = 100, s: Session = DB,
              p: Principal = Depends(admin)) -> dict:
    """``view=now``: waiting and running jobs, then those that ended in the last 24 hours. ``view=history``: jobs
    that ended, newest first, optionally one ``status``."""
    now = datetime.now(UTC)
    limit = max(1, min(limit, 500))
    if view == "history":
        q = select(Job).where(Job.status.not_in(ACTIVE))
        if status:
            q = q.where(Job.status == status)
        q = q.order_by(Job.finished_at.desc().nulls_last(), Job.created_at.desc())
    else:
        q = (select(Job).where(or_(Job.status.in_(ACTIVE), Job.finished_at > now - RECENT))
             .order_by((Job.status == "running").desc(), (Job.status == "queued").desc(),
                       Job.finished_at.desc().nulls_last(), Job.created_at))
    rows = list(s.scalars(q.limit(limit)))
    c = _Context(s, rows)
    out = [job_row(j, c, now) for j in rows]
    counts = {"running": s.scalar(select(func.count()).where(Job.status == "running")) or 0,
              "waiting": s.scalar(select(func.count()).where(Job.status == "queued",
                                                             or_(Job.attempts == 0, Job.run_after <= now))) or 0,
              "retry": s.scalar(select(func.count()).where(Job.status == "queued", Job.attempts > 0,
                                                           Job.run_after > now)) or 0,
              "dead": s.scalar(select(func.count()).where(and_(Job.status == "dead",
                                                               Job.finished_at > now - RECENT))) or 0}
    return {"jobs": out, "counts": counts}


@router.get("/jobs/{jid}")
def get_job(jid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    j = s.get(Job, jid)
    if j is None:
        raise HTTPException(404, "Auftrag nicht gefunden.")
    row = job_row(j, _Context(s, [j]), datetime.now(UTC))
    row["log"] = [{"ts": ln.ts.isoformat(), "attempt": ln.attempt, "level": _level(ln.level), "event": ln.event,
                   "message": ln.message} for ln in joblog.lines_for(s, jid)]
    return row


def _level(n: int) -> str:
    return "error" if n >= logging.ERROR else "warning" if n >= logging.WARNING else "info"


@router.get("/jobs/{jid}/log.txt", response_class=PlainTextResponse)
def download_log(jid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> PlainTextResponse:
    j = s.get(Job, jid)
    if j is None:
        raise HTTPException(404, "Auftrag nicht gefunden.")
    lines = [f"Auftrag {j.id} ({j.kind}), Status {j.status}"]
    lines += [f"{ln.ts.isoformat(timespec='seconds')}  V{ln.attempt}  {_level(ln.level).upper():7}  {ln.message}"
              for ln in joblog.lines_for(s, jid)]
    return PlainTextResponse("\n".join(lines) + "\n", headers={
        "Content-Disposition": f'attachment; filename="auftrag-{str(j.id)[:8]}.txt"'})


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    return {"ok": jobs.cancel(s, jid, by=p.name)}


@router.post("/jobs/{jid}/retry")
def retry_job(jid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    ok = jobs.retry(s, jid, by=p.name)
    if ok:
        audit.record(s, p.id, "job.retry", str(jid))
    return {"ok": ok}
