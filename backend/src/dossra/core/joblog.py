"""Per-job log, ported from Vigildex (core/joblog.py, ADR-0081) without tenants, live tail and redaction rules.

While a worker runs a handler, :data:`current` holds a :class:`JobLogBuffer`. :class:`CaptureHandler` (installed once
on the root logger by the worker) copies every record logged in that context into the buffer: ``dossra.*`` loggers
from INFO, everything else from WARNING. The worker adds its own events (started, succeeded, retry, deferred, dead,
cancelled, merged, lease_lost) and writes the buffer in the transaction that records the outcome.

Handlers can show their progress on the admin page (all optional, and no-ops outside a job):

    joblog.step("Dateien auflisten")       # a new line in the step list; the previous step counts as done
    joblog.progress(480, 3120, "Liest Ordner 2205_MFH_Lindenhof")   # counts and a short "where am I" text

Steps and counts go to ``job.progress``; together with the pending log lines they are written every few seconds
while the job runs (:data:`FLUSH_SECONDS`), so the admin page can follow a long job. Warnings a handler logs are
counted (``job.warnings``): a job that succeeds with warnings shows as "Fertig mit Hinweisen".

A handler marks a line as a success ("OK" on the page) with ``log.info(..., extra=joblog.OK)``; ``file_line``
writes the one line per file that the index and sync jobs keep (path and result).

Lines are cut at :data:`MAX_LINE` characters and capped at :data:`MAX_LINES_PER_JOB` per job over all attempts. Once
the cap is reached, handler lines are only counted and one marker line says how many were left out; the worker's
own events are always kept. Nothing here raises into the handler: a line that cannot be stored is dropped.

The buffer travels in a contextvar, so sync handlers running in ``asyncio.to_thread`` keep capturing (the thread
gets a copy of the context) and lines of different jobs never mix.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from .db import session_scope
from .models import Job, JobLog

MAX_LINE = 2000
MAX_LINES_PER_JOB = 500
FLUSH_SECONDS = 2.0

OK = {"joblog_event": "ok"}  # extra= for log calls: the line shows as "OK"

current: contextvars.ContextVar[JobLogBuffer | None] = contextvars.ContextVar("dossra_job_log", default=None)


def clean(message: str) -> str:
    message = message.replace("\x00", "")
    return message if len(message) <= MAX_LINE else message[: MAX_LINE - 1] + "…"


@dataclass
class _Line:
    ts: datetime
    level: int
    message: str
    event: str | None = None


@dataclass
class JobLogBuffer:
    """Lines, steps and counts of one attempt. Thread-safe: a sync handler logs from its own thread."""

    job_id: uuid.UUID
    attempt: int
    budget: int  # handler lines this job may still store
    pending: list[_Line] = field(default_factory=list)
    dropped: int = 0
    warnings: int = 0
    first_warning: str | None = None
    steps: list[dict] = field(default_factory=list)  # {"name", "state": running|done|failed}
    counts: dict = field(default_factory=dict)  # {"done", "total", "text"}
    _dirty: bool = False
    _flushed_at: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, level: int, message: str, *, event: str | None = None, from_handler: bool = False) -> None:
        line = _Line(datetime.now(UTC), level, clean(message), event)
        with self._lock:
            if from_handler and level >= logging.WARNING:
                self.warnings += 1
                self.first_warning = self.first_warning or line.message
            if (event is None or from_handler) and self.budget <= 0:
                self.dropped += 1
                return
            self.budget -= 1
            self.pending.append(line)

    def progress_json(self) -> dict:
        with self._lock:
            return {"steps": [dict(x) for x in self.steps], **self.counts}

    def write(self, session: Session) -> int:
        """Insert the pending lines and the current progress in ``session``. Returns how many lines."""
        with self._lock:
            lines, self.pending = self.pending, []
            if self.dropped:
                lines.append(_Line(datetime.now(UTC), logging.WARNING,
                                   f"{self.dropped} weitere Zeilen nicht gespeichert (Grenze {MAX_LINES_PER_JOB})"))
                self.dropped = 0
            dirty, self._dirty, self._flushed_at = self._dirty, False, time.monotonic()
        if lines:
            session.execute(insert(JobLog), [
                {"job_id": self.job_id, "attempt": self.attempt, "ts": ln.ts, "level": ln.level, "event": ln.event,
                 "message": ln.message} for ln in sorted(lines, key=lambda ln: ln.ts)])
        if dirty:
            session.execute(update(Job).where(Job.id == self.job_id).values(progress=self.progress_json()))
        return len(lines)

    def touch(self) -> None:
        """Progress changed: write it (and pending lines) if the last write is a few seconds old. Never raises."""
        with self._lock:
            self._dirty = True
            due = time.monotonic() - self._flushed_at >= FLUSH_SECONDS
        if not due:
            return
        try:
            with session_scope() as s:
                self.write(s)
        except Exception:  # noqa: BLE001 - progress must never break the job
            logging.getLogger("dossra.jobs").debug("job progress write failed", exc_info=True)


def step(name: str) -> None:
    """The running job starts a new part, shown in the step list: the previous step counts as done. The worker
    closes the last step when the job ends (done, or failed with the job). Outside a job it does nothing."""
    buf = current.get()
    if buf is None:
        return
    with buf._lock:
        for x in buf.steps:
            if x["state"] == "running":
                x["state"] = "done"
        buf.steps.append({"name": name, "state": "running"})
        buf.counts = {}  # counts belong to the step
    buf.touch()


def close_steps(buf: JobLogBuffer, ok: bool) -> None:
    with buf._lock:
        for x in buf.steps:
            if x["state"] == "running":
                x["state"] = "done" if ok else "failed"
        buf._dirty = True


def progress(done: int | None = None, total: int | None = None, text: str | None = None) -> None:
    """Counts and a short text for the running job (e.g. 480 of 3120 files). Outside a job it does nothing."""
    buf = current.get()
    if buf is None:
        return
    with buf._lock:
        for k, v in (("done", done), ("total", total), ("text", text)):
            if v is not None:
                buf.counts[k] = v
    buf.touch()


def stored_lines(session: Session, job_id: uuid.UUID) -> int:
    return int(session.scalar(select(func.count()).select_from(JobLog).where(JobLog.job_id == job_id)) or 0)


def append(session: Session, job: Job, level: int, message: str, *, event: str | None = None) -> None:
    """One line written outside a worker (an admin cancels or retries a job), in the caller's transaction."""
    session.execute(insert(JobLog).values(job_id=job.id, attempt=job.attempts, level=level, event=event,
                                          message=clean(message)))


def lines_for(session: Session, job_id: uuid.UUID, limit: int = MAX_LINES_PER_JOB + 50) -> list[JobLog]:
    return list(session.scalars(select(JobLog).where(JobLog.job_id == job_id).order_by(JobLog.id).limit(limit)))


def human_seconds(seconds: float) -> str:
    if seconds < 1:
        return f"{int(seconds * 1000)} ms"
    if seconds < 120:
        return f"{seconds:.1f} s"
    return f"{int(seconds // 60)} min {int(seconds % 60)} s"


class CaptureHandler(logging.Handler):
    """Root-logger handler: copies records of the running job into its buffer, and does nothing otherwise."""

    _installed: CaptureHandler | None = None

    def emit(self, record: logging.LogRecord) -> None:
        buf = current.get()
        if buf is None:
            return
        name = record.name
        if record.levelno < (logging.INFO if name.startswith("dossra") else logging.WARNING):
            return
        if name.startswith(("dossra.jobs", "sqlalchemy")):
            return  # the worker writes its own events
        try:
            msg = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                exc = record.exc_info[1]
                msg += f" ({type(exc).__name__}: {exc})"
            buf.add(record.levelno, msg, event=getattr(record, "joblog_event", None), from_handler=True)
        except Exception:  # noqa: BLE001 - logging must never break the job
            return

    @classmethod
    def install(cls) -> None:
        if cls._installed is None:
            cls._installed = cls(level=logging.INFO)
            logging.getLogger().addHandler(cls._installed)
            app_log = logging.getLogger("dossra")
            if app_log.getEffectiveLevel() > logging.INFO:  # INFO lines belong in the job log even without basicConfig
                app_log.setLevel(logging.INFO)
