"""The scheduler, ported from Vigildex (modules/scheduler/service.py, ADR-0101 leader lock) without tenants.

Tick (one transaction):

1. Due, enabled schedules are locked with ``FOR UPDATE SKIP LOCKED``, so a second scheduler skips them.
2. Per row: missed slots are coalesced into one job for the latest due slot; the job is enqueued with idempotency key
   ``sched:<schedule id>:<slot>``, so a repeated tick for the same slot creates nothing; ``next_run_at`` advances to
   the first slot after now. Jitter delays the job, not the slot.
   The job also gets dedupe key ``all`` (core/jobs.py): while one run waits, a new slot adds nothing; while one runs,
   it adds exactly one follow-up. A 15-minute sync scheduled every 5 minutes so never piles up runs.
3. Commit: jobs and advanced schedules become visible together.

Cron lines are read in the office's time zone (``DOSSRA_TIMEZONE``, default Europe/Zurich), summer time included:
"0 6 * * 1" is Monday 06:00 Swiss time all year. The admin page shows and edits them as weekdays plus a time.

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
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import jobs
from .config import get_settings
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


class LocalCron:
    """A cron line in the office's time zone. ``Cron`` (ported unchanged from Vigildex) works in UTC, so it is given
    the wall-clock time as if it were UTC, and its answers are turned back into real UTC times."""

    def __init__(self, expr: str, tz: str | None = None) -> None:
        self.cron = Cron.parse(expr)
        self.zone = ZoneInfo(tz or get_settings().timezone)

    def _wall(self, dt: datetime) -> datetime:
        return dt.astimezone(self.zone).replace(tzinfo=UTC)

    def _real(self, wall: datetime | None) -> datetime | None:
        return None if wall is None else wall.replace(tzinfo=self.zone).astimezone(UTC)

    def next_after(self, dt: datetime) -> datetime | None:
        return self._real(self.cron.next_after(self._wall(dt)))

    def prev_at_or_before(self, dt: datetime) -> datetime | None:
        return self._real(self.cron.prev_at_or_before(self._wall(dt)))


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
        nxt = LocalCron(cron).next_after(now)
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
    cron = LocalCron(sch.cron or "")
    slot = max(cron.prev_at_or_before(now) or start, start)
    nxt = cron.next_after(max(now, slot)) or now + timedelta(days=365)
    missed, t = 0, start
    while (t := cron.next_after(t)) is not None and t <= slot and missed < 10_000:
        missed += 1
    return Due(slot, nxt, missed)


def slot_key(schedule_id: uuid.UUID, slot: datetime) -> str:
    return f"sched:{schedule_id}:{_utc(slot).strftime('%Y%m%dT%H%M%SZ')}"


def enqueue_now(s: Session, sch: Schedule, *, actor_id: str | None) -> uuid.UUID | None:
    """'Jetzt ausführen'. Same dedupe key as the scheduled runs: None when a run of this job is already waiting."""
    return jobs.enqueue(s, kind=sch.operation, payload={"schedule_id": str(sch.id), "manual": True},
                        actor_id=actor_id, dedupe_key=jobs.ALL)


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
                jitter = random.uniform(0, sch.jitter_seconds) if sch.jitter_seconds else 0  # noqa: S311
                try:
                    with s.begin_nested():
                        job_id = jobs.enqueue(s, kind=sch.operation, payload={"schedule_id": str(sch.id),
                                                                              "slot": _utc(due.slot).isoformat()},
                                              idempotency_key=key, dedupe_key=jobs.ALL,
                                              run_after=now + timedelta(seconds=jitter) if jitter else None)
                except (SQLAlchemyError, ValueError) as exc:
                    sch.last_status = f"error: {type(exc).__name__}: {exc}"[:300]
                    continue
                status = "enqueued" if job_id else "skipped: a run of this job is already waiting"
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
    "sources.sync_all": {"label": "Quellen abgleichen", "interval_seconds": 900},
    "index.process_pending": {"label": "Neue Dateien indexieren", "interval_seconds": 300},
    "norms.check_watches": {"label": "Normen- und Gesetzesseiten prüfen", "cron": "0 6 * * 1"},
    "norms.check_replacements": {"label": "Ersetzte Normen melden", "cron": "30 5 * * *"},
    "grundlagen.check_deadlines": {"label": "Fristen in Verträgen melden", "cron": "35 5 * * *"},
    "housekeeping.prune": {"label": "Alte Einträge aufräumen", "cron": "15 3 * * *"},
    "daten.fetch_all": {"label": "Daten aus Bund und Kantonen abrufen", "cron": "0 9 * * *"},
    "daten.fetch_sites": {"label": "Daten zu Projektstandorten abrufen", "cron": "0 5 * * 1"},
}


def seed_system_schedules(s: Session) -> None:
    """Add missing system schedules. Existing ones keep their timing (admins may have changed it) and get the
    current label (labels are not editable)."""
    now = datetime.now(UTC)
    existing = {x.operation: x for x in s.scalars(select(Schedule))}
    for op, spec in SYSTEM_SCHEDULES.items():
        if op in existing:
            existing[op].label = spec["label"]
            continue
        s.add(Schedule(operation=op, label=spec["label"], interval_seconds=spec.get("interval_seconds"),
                       cron=spec.get("cron"), jitter_seconds=spec.get("jitter_seconds", 0), enabled=True,
                       next_run_at=first_run(spec.get("interval_seconds"), spec.get("cron"), now)))
