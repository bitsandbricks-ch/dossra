"""The scheduler, ported from Vigildex (modules/scheduler/service.py, ADR-0101 leader lock) without tenants.

Tick (one transaction):

1. Due, enabled schedules are locked with ``FOR UPDATE SKIP LOCKED``, so a second scheduler skips them.
2. Per row: missed slots are coalesced into one job for the latest due slot; the job is enqueued with idempotency key
   ``sched:<schedule id>:<slot>``, so a repeated tick for the same slot creates nothing; ``next_run_at`` advances to
   the first slot after now. Jitter delays the job, not the slot.
3. Commit: jobs and advanced schedules become visible together.

Only one process ticks: it holds a session-level PostgreSQL advisory lock on a dedicated connection, which the server
frees when that connection drops.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import random
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Connection, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import jobs
from .cron import Cron, CronError
from .db import get_engine, session_scope
from .models import Schedule

log = logging.getLogger("dossra.scheduler")

LEADER_LOCK_KEY = 0x444F_5353_5343_4844  # "DOSSSCHD"
MIN_INTERVAL_S = 60


class ScheduleError(ValueError):
    pass


def _utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(microsecond=0)


def validate_timing(interval_seconds: int | None, cron: str | None) -> None:
    if (interval_seconds is None) == (cron is None):
        raise ScheduleError("set exactly one of interval_seconds and cron")
    if interval_seconds is not None and interval_seconds < MIN_INTERVAL_S:
        raise ScheduleError(f"interval_seconds must be at least {MIN_INTERVAL_S}")
    if cron is not None:
        try:
            Cron.parse(cron)
        except CronError as exc:
            raise ScheduleError(f"cron: {exc}") from None


def first_run(interval_seconds: int | None, cron: str | None, now: datetime) -> datetime:
    if cron is not None:
        nxt = Cron.parse(cron).next_after(now)
        if nxt is None:
            raise ScheduleError("cron expression never fires")
        return nxt
    return _utc(now) + timedelta(seconds=interval_seconds or MIN_INTERVAL_S)


@dataclass(frozen=True)
class Due:
    slot: datetime
    next_run_at: datetime
    missed: int


def due_slots(sch: Schedule, now: datetime) -> Due | None:
    start = sch.next_run_at.astimezone(UTC)
    now = now.astimezone(UTC)
    if start > now:
        return None
    if sch.interval_seconds:
        n = math.floor((now - start).total_seconds() / sch.interval_seconds)
        slot = start + timedelta(seconds=n * sch.interval_seconds)
        return Due(slot, slot + timedelta(seconds=sch.interval_seconds), n)
    cron = Cron.parse(sch.cron or "")
    slot = max(cron.prev_at_or_before(now) or start, start)
    nxt = cron.next_after(max(now, slot)) or now + timedelta(days=365)
    missed, t = 0, start
    while (t := cron.next_after(t)) is not None and t <= slot and missed < 10_000:
        missed += 1
    return Due(slot, nxt, missed)


def slot_key(schedule_id: uuid.UUID, slot: datetime) -> str:
    return f"sched:{schedule_id}:{_utc(slot).strftime('%Y%m%dT%H%M%SZ')}"


def enqueue_now(s: Session, sch: Schedule, *, actor_id: str | None) -> uuid.UUID | None:
    """'Jetzt ausführen': one job per schedule and minute, so double clicks enqueue once."""
    now = _utc(datetime.now(UTC))
    return jobs.enqueue(s, kind=sch.operation, payload={"schedule_id": str(sch.id), "manual": True},
                        actor_id=actor_id, idempotency_key=f"sched:{sch.id}:now:{now.strftime('%Y%m%dT%H%M')}")


def _still_queued(s: Session, sch: Schedule, key: str) -> bool:
    if sch.last_job_id is None:
        return False
    row = s.execute(text("SELECT status, idempotency_key FROM job WHERE id = :id"), {"id": sch.last_job_id}).first()
    return row is not None and row.status == "queued" and row.idempotency_key != key


class Scheduler:
    def __init__(self, *, poll_seconds: float = 10.0) -> None:
        self.poll_seconds = poll_seconds
        self._conn: Connection | None = None
        self._stop = asyncio.Event()

    def try_lead(self) -> bool:
        if self._conn is not None:
            try:
                self._conn.execute(text("SELECT 1"))
                self._conn.commit()
                return True
            except SQLAlchemyError:
                log.warning("scheduler lost its lock connection")
                self._drop()
        try:
            conn = get_engine().connect()
            got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LEADER_LOCK_KEY}).scalar())
            conn.commit()
        except SQLAlchemyError:
            return False
        if not got:
            conn.close()
            return False
        log.info("scheduler is leader")
        self._conn = conn
        return True

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            with contextlib.suppress(SQLAlchemyError):
                conn.invalidate()  # closing the server session releases the lock; never return it to the pool
            conn.close()

    def tick(self, now: datetime | None = None) -> int:
        enqueued = 0
        with session_scope() as s:
            now = now or s.execute(text("SELECT now()")).scalar_one()
            rows = s.scalars(select(Schedule).where(Schedule.enabled, Schedule.next_run_at <= now)
                             .with_for_update(skip_locked=True).limit(100)).all()
            for sch in rows:
                try:
                    due = due_slots(sch, now)
                except CronError:
                    sch.enabled, sch.last_status = False, "error: invalid cron, schedule disabled"
                    continue
                if due is None:
                    continue
                sch.next_run_at, sch.last_run_at = due.next_run_at, now
                key = slot_key(sch.id, due.slot)
                if _still_queued(s, sch, key):
                    sch.last_status = "skipped: previous run still queued"
                    continue
                jitter = random.uniform(0, sch.jitter_seconds) if sch.jitter_seconds else 0  # noqa: S311
                try:
                    with s.begin_nested():
                        job_id = jobs.enqueue(s, kind=sch.operation, payload={"schedule_id": str(sch.id),
                                                                              "slot": _utc(due.slot).isoformat()},
                                              idempotency_key=key,
                                              run_after=now + timedelta(seconds=jitter) if jitter else None)
                except (SQLAlchemyError, ValueError) as exc:
                    sch.last_status = f"error: {type(exc).__name__}: {exc}"[:300]
                    continue
                status = "enqueued" if job_id else "duplicate slot: job already enqueued"
                if due.missed:
                    status += f" ({due.missed} missed slots coalesced)"
                sch.last_status = status
                if job_id:
                    sch.last_job_id = job_id
                    enqueued += 1
        return enqueued

    def run_once(self) -> int | None:
        if not self.try_lead():
            return None
        return self.tick()

    def stop(self) -> None:
        self._stop.set()

    async def run_forever(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    n = await asyncio.to_thread(self.run_once)
                    if n:
                        log.info("scheduler enqueued %d job(s)", n)
                except SQLAlchemyError as exc:
                    log.warning("scheduler tick failed: %s", type(exc).__name__)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=self.poll_seconds)
        finally:
            self._drop()


# System schedules, seeded by ``dossra migrate``. operation = job kind.
SYSTEM_SCHEDULES: dict[str, dict] = {
    "sources.sync_all": {"label": "NAS-Ordner abgleichen", "interval_seconds": 900},
    "index.process_pending": {"label": "Neue Dateien lesen und indexieren", "interval_seconds": 300},
    "norms.check_watches": {"label": "Normen- und Gesetzesseiten prüfen", "cron": "0 6 * * 1"},
    "norms.check_replacements": {"label": "Ersetzte Normen in Projekten melden", "cron": "30 5 * * *"},
    "housekeeping.prune": {"label": "Alte Jobs und Sitzungen löschen", "cron": "15 3 * * *"},
}


def seed_system_schedules(s: Session) -> None:
    now = datetime.now(UTC)
    existing = set(s.scalars(select(Schedule.operation)).all())
    for op, spec in SYSTEM_SCHEDULES.items():
        if op in existing:
            continue
        s.add(Schedule(operation=op, label=spec["label"], interval_seconds=spec.get("interval_seconds"),
                       cron=spec.get("cron"), jitter_seconds=spec.get("jitter_seconds", 0), enabled=True,
                       next_run_at=first_run(spec.get("interval_seconds"), spec.get("cron"), now)))
