"""Durable job queue on PostgreSQL, ported from Vigildex (core/jobs.py, ADR-0003/0004/0100) without tenants.

- ``enqueue`` inserts a job row in the caller's transaction: the job exists iff the business change commits.
- Workers claim with ``dossra_claim_jobs`` (FOR UPDATE SKIP LOCKED + lease). A crashed worker's lease expires and the
  job is claimed again, so handlers must be idempotent.
- Handlers are plain functions registered with ``@handler("kind")``. Sync or async; sync ones run in a thread.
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
import traceback
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import queue
from .db import session_scope
from .models import Job

log = logging.getLogger("dossra.jobs")

MAX_DEFER_SECONDS = 6 * 3600


class PermanentJobError(Exception):
    """Retrying cannot help (bad input, missing source). The job goes to 'dead' at once."""


class JobCancelled(Exception):
    pass


class RetryLater(Exception):
    """Retry after ``seconds`` without counting as an attempt (e.g. the NAS is not mounted yet)."""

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
    queue_name: str = "default",
    run_after: datetime | None = None,
    max_attempts: int = 5,
) -> uuid.UUID | None:
    """Insert a job in the current transaction. Returns None if a job with this idempotency key exists."""
    if kind not in _HANDLERS:
        raise ValueError(f"no handler for job kind {kind!r}")
    job_id = uuid.uuid4()
    res = session.execute(
        text(
            "INSERT INTO job (id, kind, queue, payload, status, attempts, max_attempts, run_after, idempotency_key, "
            "actor_id, created_at, updated_at) VALUES (:id, :kind, :queue, CAST(:payload AS jsonb), 'queued', 0, "
            ":max_attempts, coalesce(:run_after, now()), :key, :actor, now(), now()) "
            "ON CONFLICT (idempotency_key) DO NOTHING"
        ),
        {"id": job_id, "kind": kind, "queue": queue_name, "payload": json.dumps(payload or {}, default=str),
         "max_attempts": max_attempts, "run_after": run_after, "key": idempotency_key, "actor": actor_id},
    )
    if not res.rowcount:
        return None
    if run_after is None or run_after <= datetime.now(UTC):
        queue.announce(session, queue_name)
    return job_id


def backoff_seconds(attempt: int, base: float = 5.0, cap: float = 900.0) -> float:
    """Exponential backoff with full jitter."""
    return random.uniform(0, min(cap, base * (2 ** max(0, attempt - 1))))  # noqa: S311 - jitter, not crypto


CLAIM_SQL = """
CREATE OR REPLACE FUNCTION dossra_claim_jobs(p_queue text, p_limit int, p_worker text, p_lease_seconds int)
RETURNS TABLE(id uuid, kind text, attempts int, max_attempts int)
LANGUAGE sql VOLATILE AS $$
  UPDATE job j SET status = 'running', attempts = j.attempts + 1, worker_id = p_worker,
         lease_until = now() + make_interval(secs => p_lease_seconds), updated_at = now()
  WHERE j.id IN (
    SELECT c.id FROM job c
    WHERE c.queue = p_queue
      AND ((c.status = 'queued' AND c.run_after <= now())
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

    async def _execute(self, claimed: dict) -> str:
        job_id = claimed["id"]
        with session_scope() as s:
            job = s.get(Job, job_id)
            if job is None:
                return "invisible"
            payload, actor, cancelled = dict(job.payload), job.actor_id, job.cancel_requested_at is not None
        fn = _HANDLERS.get(claimed["kind"])
        try:
            if cancelled:
                raise JobCancelled()
            if claimed["attempts"] > claimed["max_attempts"]:
                raise PermanentJobError("attempts exhausted (lease expired repeatedly)")
            if fn is None:
                raise PermanentJobError(f"no handler for {claimed['kind']!r} in this worker")
            ctx = JobContext(job_id, claimed["kind"], payload, claimed["attempts"], actor)
            if inspect.iscoroutinefunction(fn):
                result = await fn(ctx)
            else:
                result = await asyncio.to_thread(fn, ctx)
                if inspect.isawaitable(result):
                    result = await result
            self._finish(job_id, "succeeded", result=result if isinstance(result, dict) else None)
            return "succeeded"
        except JobCancelled:
            self._finish(job_id, "cancelled", error="abgebrochen")
            return "cancelled"
        except RetryLater as exc:
            self._reschedule(job_id, min(exc.seconds, MAX_DEFER_SECONDS), str(exc), count_attempt=False)
            return "deferred"
        except PermanentJobError as exc:
            self._finish(job_id, "dead", error=str(exc))
            return "dead"
        except Exception as exc:  # noqa: BLE001 - job boundary: record and retry
            err = f"{type(exc).__name__}: {exc}"
            log.warning("job %s (%s) failed: %s\n%s", job_id, claimed["kind"], err, traceback.format_exc(limit=5))
            if claimed["attempts"] >= claimed["max_attempts"]:
                self._finish(job_id, "dead", error=err)
                return "dead"
            self._reschedule(job_id, backoff_seconds(claimed["attempts"]), err)
            return "retry"

    def _finish(self, job_id: uuid.UUID, status: str, *, result: dict | None = None, error: str | None = None) -> None:
        with session_scope() as s:
            # Row lock: a worker whose lease expired must not overwrite the outcome of the worker that took over.
            job = s.get(Job, job_id, with_for_update=True, populate_existing=True)
            if job is None or job.worker_id != self.worker_id:
                return
            job.status, job.result, job.last_error, job.lease_until = status, result, error, None
            job.finished_at = datetime.now(UTC)

    def _reschedule(self, job_id: uuid.UUID, seconds: float, error: str, *, count_attempt: bool = True) -> None:
        with session_scope() as s:
            job = s.get(Job, job_id, with_for_update=True, populate_existing=True)
            if job is None or job.worker_id != self.worker_id:
                return
            job.status, job.last_error, job.lease_until = "queued", error[:2000], None
            job.run_after = datetime.now(UTC) + timedelta(seconds=seconds)
            if not count_attempt:
                job.attempts = max(0, job.attempts - 1)


def cancel(s: Session, job_id: uuid.UUID) -> bool:
    job = s.get(Job, job_id)
    if job is None or job.status not in ("queued", "running"):
        return False
    job.cancel_requested_at = datetime.now(UTC)
    if job.status == "queued":
        job.status, job.finished_at, job.last_error = "cancelled", datetime.now(UTC), "abgebrochen"
    return True
