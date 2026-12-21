"""Job queue: duplicate protection, retries, dead jobs, leases and the job log (core/jobs.py, docs/jobs.md).

Needs Postgres: set DOSSRA_TEST_DATABASE_URL; skipped otherwise. The database is emptied and migrated again."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import reset_database
from sqlalchemy import func, select, update

DB_URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="DOSSRA_TEST_DATABASE_URL not set")

CALLS: list[str] = []


def _register_handlers() -> None:
    from dossra.core import jobs

    if "test.ok" in jobs.registered_kinds():
        return

    @jobs.handler("test.ok")
    def ok(ctx):
        logging.getLogger("dossra.test").info("working on %s", ctx.payload.get("n"))
        CALLS.append("ok")
        return {"done": 1}

    @jobs.handler("test.fails")
    def fails(ctx):
        CALLS.append("fails")
        raise RuntimeError("NAS nicht erreichbar")

    @jobs.handler("test.permanent")
    def permanent(ctx):
        raise jobs.PermanentJobError("Quelle gelöscht")

    @jobs.handler("test.warns")
    def warns(ctx):
        from dossra.core import joblog

        joblog.step("Dateien auflisten")
        joblog.progress(3, 10, "Ordner A")
        logging.getLogger("dossra.test").warning("Datei plan.pdf passwortgeschützt, übersprungen")
        joblog.step("Dateien vergleichen")
        return {"files": 10}

    @jobs.handler("test.step_fails")
    def step_fails(ctx):
        from dossra.core import joblog

        joblog.step("Verbindung zur Quelle")
        raise jobs.PermanentJobError("NAS lehnt Anmeldung ab")

    @jobs.handler("test.later")
    def later(ctx):
        raise jobs.RetryLater(600, "NAS schläft")


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", DB_URL)
    from dossra.core import config, db
    from dossra.core.schema import migrate

    config.get_settings.cache_clear()
    db.reset_engine()
    reset_database(db.get_engine())
    migrate()
    CALLS.clear()
    _register_handlers()

    yield db
    db.reset_engine()


def _enqueue(**kw):
    from dossra.core import jobs
    from dossra.core.db import session_scope

    with session_scope() as s:
        return jobs.enqueue(s, **kw)


def _job(job_id):
    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        return s.get(Job, job_id)


def _events(job_id) -> list[str]:
    from dossra.core.db import session_scope
    from dossra.core.joblog import lines_for

    with session_scope() as s:
        return [ln.event for ln in lines_for(s, job_id) if ln.event]


def _make_due(job_id) -> None:
    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        s.execute(update(Job).where(Job.id == job_id).values(run_after=datetime.now(UTC) - timedelta(seconds=1)))


def _expire_lease(job_id) -> None:
    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        s.execute(update(Job).where(Job.id == job_id).values(lease_until=datetime.now(UTC) - timedelta(seconds=1)))


def _worker():
    from dossra.core.jobs import Worker

    return Worker()


def _count(status: str, kind: str) -> int:
    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(Job).where(Job.status == status, Job.kind == kind))


# --- duplicate protection -------------------------------------------------------------------------------------------

def test_same_kind_and_key_is_queued_once(db):
    first = _enqueue(kind="test.ok", dedupe_key="quelle-1")
    assert first is not None
    assert _enqueue(kind="test.ok", dedupe_key="quelle-1") is None
    assert _enqueue(kind="test.ok", dedupe_key="quelle-2") is not None  # other key: other work
    assert _enqueue(kind="test.fails", dedupe_key="quelle-1") is not None  # other kind
    assert _enqueue(kind="test.ok") is not None and _enqueue(kind="test.ok") is not None  # no key: no protection
    assert _count("queued", "test.ok") == 4


def test_request_while_running_queues_exactly_one_follow_up(db):
    w = _worker()
    first = _enqueue(kind="test.ok", dedupe_key="k")
    assert [r["id"] for r in w.claim()] == [first]

    follow_up = _enqueue(kind="test.ok", dedupe_key="k")
    assert follow_up is not None
    assert _enqueue(kind="test.ok", dedupe_key="k") is None  # one waiting run is enough

    # The follow-up waits while the first run is still going, even for a second worker.
    assert _worker().claim() == []
    asyncio.run(w._execute({"id": first, "kind": "test.ok", "attempts": 1, "max_attempts": 5}))
    assert _job(first).status == "succeeded"
    assert [r["id"] for r in _worker().claim()] == [follow_up]


def test_schedule_every_5_minutes_for_a_15_minute_job_adds_one_waiting_run(db):
    from dossra.core.db import session_scope
    from dossra.core.models import Schedule
    from dossra.core.scheduler import Scheduler

    now = datetime.now(UTC).replace(microsecond=0)
    with session_scope() as s:
        s.add(Schedule(operation="test.ok", label="Test", interval_seconds=300, enabled=True,
                       next_run_at=now - timedelta(minutes=20)))
    sched, w = Scheduler(), _worker()

    assert sched.tick(now - timedelta(minutes=19)) == 1
    assert len(w.claim()) == 1  # the long run starts and keeps going
    assert sched.tick(now - timedelta(minutes=14)) == 1  # the follow-up
    assert sched.tick(now - timedelta(minutes=9)) == 0
    assert sched.tick(now - timedelta(minutes=4)) == 0
    assert _count("running", "test.ok") == 1
    assert _count("queued", "test.ok") == 1
    with session_scope() as s:
        status = s.scalar(select(Schedule.last_status).where(Schedule.operation == "test.ok"))
    assert status.startswith("skipped: a run of this job is already waiting")


def test_failed_run_hands_its_retry_to_the_waiting_follow_up(db):
    w = _worker()
    first = _enqueue(kind="test.fails", dedupe_key="k")
    w.claim()
    follow_up = _enqueue(kind="test.fails", dedupe_key="k")
    outcome = asyncio.run(w._execute({"id": first, "kind": "test.fails", "attempts": 1, "max_attempts": 5}))
    assert outcome == "merged"
    assert _job(first).status == "merged"
    assert "merged" in _events(first)
    assert _job(follow_up).status == "queued"


# --- retries and dead jobs ------------------------------------------------------------------------------------------

def test_failure_is_retried_with_backoff_then_dead(db):
    jid = _enqueue(kind="test.fails", max_attempts=2)
    w = _worker()
    assert asyncio.run(w.run_once()) == 1
    j = _job(jid)
    assert (j.status, j.attempts) == ("queued", 1)
    assert j.last_error == "RuntimeError: NAS nicht erreichbar"
    assert j.run_after > datetime.now(UTC) - timedelta(seconds=1)

    _make_due(jid)
    assert asyncio.run(w.run_once()) == 1
    j = _job(jid)
    assert (j.status, j.attempts) == ("dead", 2)
    assert _events(jid) == ["started", "retry", "started", "dead"]


def test_permanent_error_goes_dead_at_once(db):
    jid = _enqueue(kind="test.permanent")
    asyncio.run(_worker().run_once())
    j = _job(jid)
    assert (j.status, j.attempts, j.last_error) == ("dead", 1, "Quelle gelöscht")


def test_retry_later_does_not_count_as_attempt(db):
    jid = _enqueue(kind="test.later")
    asyncio.run(_worker().run_once())
    j = _job(jid)
    assert (j.status, j.attempts) == ("queued", 0)
    assert j.run_after > datetime.now(UTC) + timedelta(minutes=9)
    assert _events(jid)[-1] == "deferred"


def test_admin_retry_requeues_a_dead_job(db):
    from dossra.core import jobs
    from dossra.core.db import session_scope

    jid = _enqueue(kind="test.permanent", dedupe_key="k")
    asyncio.run(_worker().run_once())
    with session_scope() as s:
        assert jobs.retry(s, jid, by="Test")
    j = _job(jid)
    assert (j.status, j.attempts, j.last_error) == ("queued", 0, None)
    with session_scope() as s:
        assert not jobs.retry(s, jid)  # already queued


def test_cancel_queued_job(db):
    from dossra.core import jobs
    from dossra.core.db import session_scope

    jid = _enqueue(kind="test.ok")
    with session_scope() as s:
        assert jobs.cancel(s, jid, by="Test")
    assert _job(jid).status == "cancelled"
    assert asyncio.run(_worker().run_once()) == 0


# --- leases ---------------------------------------------------------------------------------------------------------

def test_expired_lease_is_taken_over_and_the_old_worker_cannot_overwrite(db):
    jid = _enqueue(kind="test.ok")
    a, b = _worker(), _worker()
    assert [r["id"] for r in a.claim()] == [jid]
    assert b.claim() == []  # lease still valid

    _expire_lease(jid)
    rows = b.claim()
    assert [(r["id"], r["attempts"]) for r in rows] == [(jid, 2)]

    # The first worker comes back late: its outcome is ignored.
    assert asyncio.run(a._execute({"id": jid, "kind": "test.ok", "attempts": 1, "max_attempts": 5})) == "lease_lost"
    j = _job(jid)
    assert (j.status, j.worker_id) == ("running", b.worker_id)

    assert asyncio.run(b._execute(rows[0])) == "succeeded"
    assert _job(jid).status == "succeeded"
    assert "lease_lost" in _events(jid)


def test_lease_expiring_again_and_again_ends_dead(db):
    jid = _enqueue(kind="test.ok", max_attempts=1)
    w = _worker()
    w.claim()
    _expire_lease(jid)
    rows = w.claim()
    assert rows[0]["attempts"] == 2
    assert asyncio.run(w._execute(rows[0])) == "dead"
    assert _job(jid).last_error == "attempts exhausted (lease expired repeatedly)"
    assert CALLS == []


def test_expired_running_job_is_reclaimed_before_its_follow_up(db):
    first = _enqueue(kind="test.ok", dedupe_key="k")
    w = _worker()
    w.claim()
    follow_up = _enqueue(kind="test.ok", dedupe_key="k")
    _expire_lease(first)
    assert [r["id"] for r in _worker().claim()] == [first]
    assert _job(follow_up).status == "queued"


# --- job log --------------------------------------------------------------------------------------------------------

def test_job_log_keeps_handler_lines_and_outcome(db):
    from dossra.core.db import session_scope
    from dossra.core.joblog import lines_for

    jid = _enqueue(kind="test.ok", payload={"n": 7})
    asyncio.run(_worker().run_once())
    with session_scope() as s:
        lines = lines_for(s, jid)
    messages = [ln.message for ln in lines]
    assert lines[0].event == "started"
    assert "working on 7" in messages
    assert "Ergebnis: done=1" in messages
    assert lines[-1].event == "succeeded"


def test_request_while_one_waits_is_merged_and_logged(db):
    from dossra.core.db import session_scope
    from dossra.core.models import User

    with session_scope() as s:
        u = User(email="l.muster@test.local", name="L. Muster", role="admin", nas_groups=[])
        s.add(u)
        s.flush()
        uid = str(u.id)
    waiting = _enqueue(kind="test.ok", dedupe_key="k")
    assert _enqueue(kind="test.ok", dedupe_key="k", actor_id=uid) is None
    assert _enqueue(kind="test.ok", dedupe_key="k", payload={"schedule_id": "x"}) is None
    assert _job(waiting).merged == 2
    with session_scope() as s:
        from dossra.core.joblog import lines_for

        messages = [ln.message for ln in lines_for(s, waiting)]
    assert messages == ["Anfrage von L. Muster zusammengelegt (wartet schon)",
                        "Anfrage von Zeitplan zusammengelegt (wartet schon)"]


def test_index_rebuild_holds_back_other_index_jobs(db):
    import dossra.modules.indexing  # noqa: F401 - registers the index handlers

    rebuild = _enqueue(kind="index.rebuild", dedupe_key="all")
    assert [r["id"] for r in _worker().claim()] == [rebuild]
    pending = _enqueue(kind="index.process_pending", dedupe_key="all")
    other = _enqueue(kind="test.ok")
    w = _worker()
    w.batch = 5
    assert [r["id"] for r in w.claim()] == [other]  # index job waits, others go on
    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        s.get(Job, rebuild).status = "succeeded"
    assert [r["id"] for r in _worker().claim()] == [pending]


def test_warnings_steps_and_progress_are_kept(db):
    jid = _enqueue(kind="test.warns")
    asyncio.run(_worker().run_once())
    j = _job(jid)
    assert (j.status, j.warnings) == ("succeeded", 1)
    assert j.progress["steps"] == [{"name": "Dateien auflisten", "state": "done"},
                                   {"name": "Dateien vergleichen", "state": "done"}]


def test_failed_job_marks_its_running_step_failed(db):
    jid = _enqueue(kind="test.step_fails")
    asyncio.run(_worker().run_once())
    assert _job(jid).progress["steps"] == [{"name": "Verbindung zur Quelle", "state": "failed"}]


# --- schedules in Swiss time ----------------------------------------------------------------------------------------

def test_cron_runs_at_swiss_wall_time_in_winter_and_summer():
    from dossra.core.scheduler import LocalCron

    monday_6 = LocalCron("0 6 * * 1", "Europe/Zurich")
    assert monday_6.next_after(datetime(2027, 1, 1, tzinfo=UTC)) == datetime(2027, 1, 4, 5, 0, tzinfo=UTC)  # CET
    assert monday_6.next_after(datetime(2027, 7, 1, tzinfo=UTC)) == datetime(2027, 7, 5, 4, 0, tzinfo=UTC)  # CEST
    assert monday_6.prev_at_or_before(datetime(2027, 7, 5, 4, 0, tzinfo=UTC)) == datetime(2027, 7, 5, 4, 0, tzinfo=UTC)


# --- admin API ------------------------------------------------------------------------------------------------------

@pytest.fixture()
def client(db, tmp_path, monkeypatch):
    import base64

    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOSSRA_SECRET_KEY", base64.b64encode(os.urandom(32)).decode())
    from fastapi.testclient import TestClient

    from dossra.core import config, crypto
    from dossra.core.auth import hash_password
    from dossra.core.db import session_scope
    from dossra.core.models import User

    config.get_settings.cache_clear()
    crypto._key.cache_clear()
    with session_scope() as s:
        s.add(User(email="admin@test.local", name="Admin", role="admin", nas_groups=[],
                   password_hash=hash_password("admin-passwort-1")))
    from dossra.app import create_app

    c = TestClient(create_app())
    assert c.post("/api/auth/login", json={"email": "admin@test.local", "password": "admin-passwort-1"}).status_code == 200
    return c


def test_admin_api_shows_states_steps_and_log(client):
    w = _worker()
    running = _enqueue(kind="test.ok", dedupe_key="k")
    w.claim()
    follow_up = _enqueue(kind="test.ok", dedupe_key="k")
    _enqueue(kind="test.ok", dedupe_key="k")  # merged into the follow-up
    hints = _enqueue(kind="test.warns")
    asyncio.run(_worker().run_once())

    body = client.get("/api/admin/jobs").json()
    rows = {r["id"]: r for r in body["jobs"]}
    assert rows[str(running)]["state"] == "running"
    assert rows[str(follow_up)]["state"] == "waiting_same"
    assert rows[str(follow_up)]["merged"] == 1
    assert rows[str(hints)]["state"] == "succeeded_hints"
    assert rows[str(hints)]["stand"] == "Datei plan.pdf passwortgeschützt, übersprungen"
    assert body["counts"]["running"] == 1

    detail = client.get(f"/api/admin/jobs/{hints}").json()
    assert [x["level"] for x in detail["log"]].count("warning") == 1
    assert detail["steps"][0]["name"] == "Dateien auflisten"
    text = client.get(f"/api/admin/jobs/{hints}/log.txt").text
    assert "passwortgeschützt" in text

    history = client.get("/api/admin/jobs", params={"view": "history"}).json()["jobs"]
    assert [r["id"] for r in history] == [str(hints)]


def test_admin_api_retry_and_cancel(client):
    dead = _enqueue(kind="test.permanent")
    asyncio.run(_worker().run_once())
    assert client.post(f"/api/admin/jobs/{dead}/retry").json() == {"ok": True}
    assert client.post(f"/api/admin/jobs/{dead}/cancel").json() == {"ok": True}
    assert _job(dead).status == "cancelled"
