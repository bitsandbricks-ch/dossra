"""Durable job queue on PostgreSQL, ported from Vigildex (core/jobs.py, ADR-0003/0004/0081/0100) without tenants.

- ``enqueue`` inserts a job row in the caller's transaction: the job exists iff the business change commits.
- Workers claim with ``dossra_claim_jobs`` (FOR UPDATE SKIP LOCKED + lease). A crashed worker's lease expires and the
  job is claimed again, so handlers must be idempotent.
- Handlers are plain functions registered with ``@handler("kind")``. Sync or async; sync ones run in a thread.
- States: queued -> running -> succeeded | dead | cancelled | merged. A failed attempt goes back to queued with
  ``last_error`` and a back-off, until ``max_attempts``; ``PermanentJobError`` goes to dead at once.
- Duplicate protection (``dedupe_key``): at most one queued and one running job per kind and key. A request while
  one waits is merged into the waiting job (``merged`` counts them, the log names who asked); a request while one
  runs queues exactly one follow-up, which the claim holds back until the running one has ended. While
  ``index.rebuild`` runs, the other ``index.*`` jobs are held back too. See docs/jobs.md.
- Every job keeps a log (core/joblog.py) for the admin jobs page.
- Wake-ups use PostgreSQL NOTIFY inside the enqueuing transaction (core/queue.py). They are hints only: a lost one
  costs latency, never a lost job, because workers also poll.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import os
import random
import socket
import time
import traceback
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import joblog, queue
from .db import session_scope
from .models import Job, User

log = logging.getLogger("dossra.jobs")

MAX_DEFER_SECONDS = 6 * 3600
ALL = "all"  # dedupe key for jobs that work on the whole office (one index, one norm register)


class PermanentJobError(Exception):
    """Retrying cannot help (bad input, missing source). The job goes to 'dead' at once."""


class JobCancelled(Exception):
    pass


class RetryLater(Exception):
    """Retry after ``seconds`` without counting as an attempt (e.g. the NAS is not reachable yet)."""

    def __init__(self, seconds: float, reason: str = "retry later") -> None:
        super().__init__(reason)
        self.seconds = seconds


@dataclass(frozen=True)
class JobContext:
    job_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempt: int
    actor_id: str | None


Handler = Callable[[JobContext], Any | Awaitable[Any]]
_HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        if kind in _HANDLERS and _HANDLERS[kind] is not fn:
            raise ValueError(f"job handler {kind!r} registered twice")
        _HANDLERS[kind] = fn
        return fn

    return deco


def registered_kinds() -> list[str]:
    return sorted(_HANDLERS)


def enqueue(
    session: Session,
    *,
    kind: str,
    payload: dict[str, Any] | None = None,
    actor_id: str | None = None,
    idempotency_key: str | None = None,
    dedupe_key: str | None = None,
    queue_name: str = "default",
    run_after: datetime | None = None,
    max_attempts: int = 5,
) -> uuid.UUID | None:
    """Insert a job in the current transaction. Returns its id, or None when nothing was added because

    - a job with this ``idempotency_key`` exists (any state: "this exact request was already made"), or
    - a job of this kind and ``dedupe_key`` is already queued ("the same work is already waiting").

    A job of this kind and ``dedupe_key`` that is *running* does not block: the new job is its follow-up and waits.
    """
    if kind not in _HANDLERS:
        raise ValueError(f"no handler for job kind {kind!r}")
    job_id = uuid.uuid4()
    # No conflict target: DO NOTHING covers both the idempotency key and the "one queued per kind and dedupe key"
    # partial unique index (uq_job_dedupe_queued).
    res = session.execute(
        text(
            "INSERT INTO job (id, kind, queue, payload, status, attempts, max_attempts, run_after, idempotency_key, "
            "dedupe_key, actor_id, created_at, updated_at) VALUES (:id, :kind, :queue, CAST(:payload AS jsonb), "
            "'queued', 0, :max_attempts, coalesce(:run_after, now()), :key, :dedupe, :actor, now(), now()) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": job_id, "kind": kind, "queue": queue_name, "payload": json.dumps(payload or {}, default=str),
         "max_attempts": max_attempts, "run_after": run_after, "key": idempotency_key, "dedupe": dedupe_key,
         "actor": actor_id},
    )
    if not res.rowcount:
        if dedupe_key is not None:
            _merge(session, kind, dedupe_key, actor_id, payload or {})
        return None
    if run_after is None or run_after <= datetime.now(UTC):
        queue.announce(session, queue_name)
    return job_id


def _merge(session: Session, kind: str, dedupe_key: str, actor_id: str | None, payload: dict) -> None:
    """A request for work that already waits: count it on the waiting job and say who asked, in its log."""
    job = session.scalar(select(Job).where(Job.kind == kind, Job.dedupe_key == dedupe_key, Job.status == "queued")
                         .with_for_update())
    if job is None:  # the conflict was the idempotency key, not a waiting job
        return
    job.merged += 1
    joblog.append(session, job, logging.INFO, f"Anfrage von {requested_by(session, actor_id, payload)} zusammengelegt "
                  "(wartet schon)", event="merged")


def requested_by(session: Session, actor_id: str | None, payload: dict) -> str:
    """Who started a job, in words: a person's name, "Zeitplan" or "automatisch"."""
    if actor_id:
        with contextlib.suppress(ValueError):
            name = session.scalar(select(User.name).where(User.id == uuid.UUID(actor_id)))
            if name:
                return name
    return "Zeitplan" if payload.get("schedule_id") and not payload.get("manual") else "automatisch"


def backoff_seconds(attempt: int, base: float = 5.0, cap: float = 900.0) -> float:
    """Exponential backoff with full jitter."""
    return random.uniform(0, min(cap, base * (2 ** max(0, attempt - 1))))  # noqa: S311 - jitter, not crypto


# Recreated by every `dossra migrate` (core/schema.py), so changing it needs no Alembic migration.
# A queued job is held back while a job of the same kind and dedupe key is running: that is what makes a job that
# was enqueued during a run a follow-up instead of a second run in parallel. Likewise every other index.* job waits
# while index.rebuild runs (the rebuild replaces the whole index).
CLAIM_SQL = """
CREATE OR REPLACE FUNCTION dossra_claim_jobs(p_queue text, p_limit int, p_worker text, p_lease_seconds int)
RETURNS TABLE(id uuid, kind text, attempts int, max_attempts int)
LANGUAGE sql VOLATILE AS $$
  UPDATE job j SET status = 'running', attempts = j.attempts + 1, worker_id = p_worker,
         lease_until = now() + make_interval(secs => p_lease_seconds), updated_at = now()
  WHERE j.id IN (
    SELECT c.id FROM job c
    WHERE c.queue = p_queue
      AND ((c.status = 'queued' AND c.run_after <= now()
            AND (c.dedupe_key IS NULL OR NOT EXISTS (
              SELECT 1 FROM job r WHERE r.status = 'running' AND r.kind = c.kind AND r.dedupe_key = c.dedupe_key))
            AND NOT (c.kind LIKE 'index.%' AND c.kind <> 'index.rebuild' AND EXISTS (
              SELECT 1 FROM job r WHERE r.status = 'running' AND r.kind = 'index.rebuild')))
           OR (c.status = 'running' AND c.lease_until < now()))
    ORDER BY c.run_after
    FOR UPDATE SKIP LOCKED
    LIMIT least(p_limit, 100))
  RETURNING j.id, j.kind, j.attempts, j.max_attempts
$$
"""


class Worker:
    def __init__(self, queue_name: str = "default", *, batch: int = 1, lease_seconds: int = 900,
                 poll_seconds: float = 2.0) -> None:
        self.queue = queue_name
        self.batch = batch
        self.lease_seconds = lease_seconds
        self.poll_seconds = poll_seconds
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._stop = asyncio.Event()
        joblog.CaptureHandler.install()

    def stop(self) -> None:
        self._stop.set()

    def claim(self) -> list[dict]:
        with session_scope() as s:
            rows = s.execute(text("SELECT * FROM dossra_claim_jobs(:q, :n, :w, :l)"),
                             {"q": self.queue, "n": self.batch, "w": self.worker_id, "l": self.lease_seconds}).mappings()
            return [dict(r) for r in rows]

    async def run_once(self) -> int:
        claimed = await asyncio.to_thread(self.claim)
        for row in claimed:
            await self._execute(row)
        return len(claimed)

    async def run_forever(self) -> None:
        log.info("worker %s on queue %s", self.worker_id, self.queue)
        while not self._stop.is_set():
            try:
                n = await self.run_once()
            except Exception:  # database restart: keep the worker alive
                log.exception("worker loop failed")
                n = 0
            if n == 0:
                waiter = asyncio.ensure_future(queue.wait(self.queue, self.poll_seconds))
                stopper = asyncio.ensure_future(self._stop.wait())
                await asyncio.wait({waiter, stopper}, timeout=self.poll_seconds + 1, return_when=asyncio.FIRST_COMPLETED)
                for t in (waiter, stopper):
                    if not t.done():
                        t.cancel()
                        with contextlib.suppress(BaseException):
                            await t

    def _start(self, claimed: dict) -> tuple[dict, joblog.JobLogBuffer] | None:
        """Read the job and write its 'started' line at once, so the admin page shows a running job's log."""
        job_id, attempt = claimed["id"], claimed["attempts"]
        with session_scope() as s:
            job = s.get(Job, job_id)
            if job is None:
                return None
            snap = {"payload": dict(job.payload), "actor": job.actor_id, "cancelled": job.cancel_requested_at is not None,
                    "previous_error": job.last_error}
            job.progress, job.warnings, job.started_at, job.finished_at = None, 0, datetime.now(UTC), None
            buf = joblog.JobLogBuffer(job_id, attempt, joblog.MAX_LINES_PER_JOB - joblog.stored_lines(s, job_id))
            buf.add(logging.INFO, f"Versuch {attempt} von {claimed['max_attempts']} gestartet auf {self.worker_id}",
                    event="started")
            if attempt > 1 and job.last_error:
                buf.add(logging.INFO, f"Letzter Versuch endete mit: {job.last_error}")
            buf.write(s)
        return snap, buf

    async def _execute(self, claimed: dict) -> str:
        job_id, kind = claimed["id"], claimed["kind"]
        started = await asyncio.to_thread(self._start, claimed)
        if started is None:
            return "invisible"
        snap, buf = started
        t0 = time.monotonic()
        token = joblog.current.set(buf)
        fn = _HANDLERS.get(kind)
        try:
            if snap["cancelled"]:
                raise JobCancelled()
            if claimed["attempts"] > claimed["max_attempts"]:
                # Only reachable when leases keep expiring (worker crash, handler hangs): stop the crash loop.
                raise PermanentJobError("attempts exhausted (lease expired repeatedly)")
            if fn is None:
                raise PermanentJobError(f"no handler for {kind!r} in this worker")
            ctx = JobContext(job_id, kind, snap["payload"], claimed["attempts"], snap["actor"])
            if inspect.iscoroutinefunction(fn):
                result = await fn(ctx)
            else:
                result = await asyncio.to_thread(fn, ctx)
                if inspect.isawaitable(result):
                    result = await result
            if isinstance(result, dict) and result:
                buf.add(logging.INFO, "Ergebnis: " + ", ".join(f"{k}={v}" for k, v in result.items()))
            return self._finish(job_id, "succeeded", buf, t0, result=result if isinstance(result, dict) else None)
        except JobCancelled:
            return self._finish(job_id, "cancelled", buf, t0, error="abgebrochen")
        except RetryLater as exc:
            return self._reschedule(job_id, min(exc.seconds, MAX_DEFER_SECONDS), str(exc), buf, t0, count_attempt=False)
        except PermanentJobError as exc:
            buf.add(logging.ERROR, f"Fehler: {exc} (bleibend, kein neuer Versuch)")
            return self._finish(job_id, "dead", buf, t0, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - job boundary: record and retry
            err = f"{type(exc).__name__}: {exc}"
            log.warning("job %s (%s) failed: %s\n%s", job_id, kind, err, traceback.format_exc(limit=5))
            buf.add(logging.ERROR, f"Fehler: {err}")
            buf.add(logging.ERROR, "".join(traceback.format_exception(exc, limit=5)).rstrip()[-1500:])
            if claimed["attempts"] >= claimed["max_attempts"]:
                buf.add(logging.INFO, f"Kein neuer Versuch: Versuch {claimed['attempts']} von "
                        f"{claimed['max_attempts']} war der letzte")
                return self._finish(job_id, "dead", buf, t0, error=err)
            return self._reschedule(job_id, backoff_seconds(claimed["attempts"]), err, buf, t0)
        finally:
            joblog.current.reset(token)

    def _owned(self, s: Session, job_id: uuid.UUID, buf: joblog.JobLogBuffer, outcome: str) -> Job | None:
        """The job row, locked, if this worker still holds it. A worker whose lease expired must not overwrite the
        outcome of the worker that took over (the claim skips locked rows, so check and write cannot interleave)."""
        job = s.get(Job, job_id, with_for_update=True, populate_existing=True)
        if job is None or job.worker_id != self.worker_id:
            buf.add(logging.WARNING, f"Lease verloren: ein anderer Worker hat den Auftrag übernommen; sein Ergebnis "
                    f"gilt (dieser Versuch endete: {outcome})", event="lease_lost")
            if job is not None:
                buf.write(s)
            return None
        return job

    def _finish(self, job_id: uuid.UUID, status: str, buf: joblog.JobLogBuffer, t0: float, *,
                result: dict | None = None, error: str | None = None) -> str:
        with session_scope() as s:
            job = self._owned(s, job_id, buf, status)
            if job is None:
                return "lease_lost"
            job.status, job.result, job.last_error, job.lease_until = status, result, error, None
            job.finished_at, job.warnings = datetime.now(UTC), buf.warnings
            joblog.close_steps(buf, ok=status == "succeeded")
            took = joblog.human_seconds(time.monotonic() - t0)
            level = logging.INFO if status == "succeeded" else logging.ERROR if status == "dead" else logging.WARNING
            buf.add(level, f"{status} nach {took}" + (f": {error}" if error else ""), event=status)
            buf.write(s)
        return status

    def _reschedule(self, job_id: uuid.UUID, seconds: float, error: str, buf: joblog.JobLogBuffer, t0: float, *,
                    count_attempt: bool = True) -> str:
        event = "retry" if count_attempt else "deferred"
        with session_scope() as s:
            job = self._owned(s, job_id, buf, event)
            if job is None:
                return "lease_lost"
            if job.dedupe_key is not None:
                waiting = s.scalar(select(Job.id).where(Job.kind == job.kind, Job.dedupe_key == job.dedupe_key,
                                                        Job.status == "queued", Job.id != job.id))
                if waiting is not None:
                    # Only one job per kind and key may wait. The follow-up does the same work, so it is the retry.
                    job.status, job.last_error, job.lease_until = "merged", error[:2000], None
                    job.finished_at = datetime.now(UTC)
                    buf.add(logging.WARNING, f"Kein eigener neuer Versuch: zusammengelegt mit dem wartenden Auftrag "
                            f"{waiting}", event="merged")
                    buf.write(s)
                    return "merged"
            joblog.close_steps(buf, ok=False)
            job.status, job.last_error, job.lease_until = "queued", error[:2000], None
            job.run_after = datetime.now(UTC) + timedelta(seconds=max(1.0, seconds))
            if not count_attempt:
                job.attempts = max(0, job.attempts - 1)
            why = "Neuer Versuch" if count_attempt else "Zurückgestellt (zählt nicht als Versuch)"
            buf.add(logging.WARNING, f"{why} um {job.run_after.isoformat(timespec='seconds')} nach "
                    f"{joblog.human_seconds(time.monotonic() - t0)}: {error}", event=event)
            buf.write(s)
        return event


def cancel(s: Session, job_id: uuid.UUID, by: str = "Admin") -> bool:
    """Admin action. A queued job is cancelled at once. A running one is marked: the current run finishes, but it is
    not tried again (the next claim ends it as cancelled)."""
    job = s.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.status not in ("queued", "running"):
        return False
    job.cancel_requested_at = datetime.now(UTC)
    if job.status == "queued":
        job.status, job.finished_at, job.last_error = "cancelled", datetime.now(UTC), "abgebrochen"
        joblog.append(s, job, logging.WARNING, f"Abgebrochen von {by}", event="cancelled")
    else:
        joblog.append(s, job, logging.WARNING, f"Abbruch angefordert von {by}", event="cancel_requested")
    return True


def retry(s: Session, job_id: uuid.UUID, by: str = "Admin") -> bool:
    """Admin action: put a dead, cancelled or merged job back in the queue with fresh attempts. False when the job is not
    dead or cancelled, or when the same work (kind and dedupe key) is already waiting."""
    job = s.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.status not in ("dead", "cancelled", "merged"):
        return False
    if job.dedupe_key is not None and s.scalar(select(Job.id).where(
            Job.kind == job.kind, Job.dedupe_key == job.dedupe_key, Job.status == "queued")) is not None:
        return False
    job.status, job.attempts, job.run_after, job.last_error = "queued", 0, datetime.now(UTC), None
    job.cancel_requested_at = job.finished_at = job.lease_until = None
    joblog.append(s, job, logging.INFO, f"Erneut eingereiht von {by}", event="requeued")
    queue.announce(s, job.queue)
    return True
