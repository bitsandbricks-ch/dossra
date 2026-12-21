"""Wake-ups for idle workers via PostgreSQL LISTEN/NOTIFY, after Vigildex's core/queue/postgres.py (ADR-0100).

``announce`` sends NOTIFY inside the enqueuing transaction, so PostgreSQL delivers it exactly when the transaction
commits. One background thread per process LISTENs and sets an event per queue. Hints only: workers still poll.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time

import psycopg
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .config import get_settings

log = logging.getLogger("dossra.queue")

CHANNEL = "dossra_jobs"
_events: dict[str, threading.Event] = {}
_lock = threading.Lock()
_listener: threading.Thread | None = None


def announce(session: Session, queue_name: str) -> None:
    session.execute(text("SELECT pg_notify(:c, :q)"), {"c": CHANNEL, "q": queue_name})


def _event(queue_name: str) -> threading.Event:
    with _lock:
        return _events.setdefault(queue_name, threading.Event())


def _listen_forever() -> None:
    url = make_url(get_settings().database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    while True:
        try:
            with psycopg.connect(url, autocommit=True) as conn:
                conn.execute(f"LISTEN {CHANNEL}")
                for note in conn.notifies():
                    _event(note.payload).set()
        except Exception as exc:  # noqa: BLE001 - reconnect after a database restart
            log.warning("queue listener: %s; reconnecting", type(exc).__name__)
            time.sleep(5)


def start_listener() -> None:
    global _listener
    with _lock:
        if _listener is None:
            _listener = threading.Thread(target=_listen_forever, name="dossra-queue-listen", daemon=True)
            _listener.start()


async def wait(queue_name: str, timeout: float) -> bool:
    """Wait for a wake-up or the timeout. True when woken."""
    start_listener()
    ev = _event(queue_name)
    woken = await asyncio.to_thread(ev.wait, timeout)
    ev.clear()
    return woken
