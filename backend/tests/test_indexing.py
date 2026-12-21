"""Indexing jobs against a real Postgres: sync a local folder, read the pending files, and check that a second sync
does not read unchanged files again. Needs a throwaway database:
``DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test`` (all tables in it are dropped).
Skipped when the variable is not set."""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOSSRA_INDEX_WORKERS", "3")
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Source
    from dossra.core.schema import migrate
    from dossra.modules import indexing
    from dossra.search.index import SearchIndex, reset_index

    get_settings.cache_clear()
    reset_engine()
    reset_index()
    reset_database(get_engine())
    migrate()

    share = tmp_path / "share"
    (share / "Projekte").mkdir(parents=True)
    for i in range(5):
        (share / f"Projekte/notiz{i}.txt").write_text(f"Notiz {i} Brandschutz")
    (share / "Projekte/kaputt.pdf").write_bytes(b"%PDF-1.4 broken")

    with session_scope() as s:
        src = Source(name="Demo", provider_id="local.folder", settings={"root_path": str(share)}, default_groups=["*"])
        s.add(src)
        s.flush()
        sid = str(src.id)

    # Count what the indexer reads and how often it commits to the index while reading.
    calls = {"extract": [], "commits": 0}
    real_extract, real_replace = indexing.extract, SearchIndex.replace_many

    def counting_extract(data, ext, **kw):
        calls["extract"].append(kw.get("path"))
        return real_extract(data, ext, **kw)

    def counting_replace(self, items):
        calls["commits"] += 1
        return real_replace(self, items)

    monkeypatch.setattr(indexing, "extract", counting_extract)
    monkeypatch.setattr(SearchIndex, "replace_many", counting_replace)

    def run() -> dict:
        """One sync and every process_pending batch after it, as the job queue would run them."""
        from dossra.core.jobs import JobContext

        def ctx(payload=None):
            return JobContext(job_id=uuid.uuid4(), kind="", payload=payload or {}, attempt=1, actor_id=None)

        calls["extract"].clear()
        calls["commits"] = 0
        result = indexing.sync_source(ctx({"source_id": sid}))
        calls["commits"] = 0  # the sync itself writes new files by name; count the reading only
        while indexing.process_pending(ctx()).get("more"):
            pass
        return result

    def statuses() -> dict[str, str]:
        from sqlalchemy import select

        from dossra.core.models import Document

        with session_scope() as s:
            return {d.name: d.status for d in s.scalars(select(Document))}

    yield {"share": share, "run": run, "calls": calls, "statuses": statuses}
    reset_index()
    reset_engine()
    get_settings.cache_clear()


def test_files_are_read_side_by_side_and_written_with_one_commit(env):
    from dossra.search.index import get_index

    result = env["run"]()
    assert result["new"] == 6
    assert sorted(env["calls"]["extract"]) == ["Projekte/kaputt.pdf"] + [f"Projekte/notiz{i}.txt" for i in range(5)]
    assert env["calls"]["commits"] == 1  # one batch, one index commit
    st = env["statuses"]()
    assert st.pop("kaputt.pdf") == "error"  # a broken file does not stop the others
    assert set(st.values()) == {"indexed"}
    assert get_index().num_docs() == 6


def test_unchanged_file_is_not_read_again(env):
    env["run"]()
    again = env["run"]()
    assert again["new"] == 0 and again["changed"] == 0 and again["unchanged"] == 6
    assert env["calls"]["extract"] == []  # nothing is read, not even the broken PDF

    changed = env["share"] / "Projekte/notiz2.txt"
    changed.write_text("Notiz 2 Brandschutz, ergänzt")
    t = time.time() + 5
    os.utime(changed, (t, t))
    third = env["run"]()
    assert third["changed"] == 1
    assert env["calls"]["extract"] == ["Projekte/notiz2.txt"]
    assert env["statuses"]()["notiz2.txt"] == "indexed"


def test_file_with_an_error_is_tried_again_after_a_day(env):
    from sqlalchemy import update

    from dossra.core.db import session_scope
    from dossra.core.models import Document

    env["run"]()
    with session_scope() as s:
        s.execute(update(Document).where(Document.name == "kaputt.pdf")
                  .values(indexed_at=datetime.now(UTC) - timedelta(days=2)))
    assert env["run"]()["changed"] == 1
    assert env["calls"]["extract"] == ["Projekte/kaputt.pdf"]


def test_sync_leaves_files_of_a_running_reading_job_alone(env):
    """Files a reading job has claimed stay "processing" until its index commit. A sync in between must not put them
    back in the queue (they would be read twice); after a crash (no reading job running) it does."""
    from sqlalchemy import text, update

    from dossra.core import jobs
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    env["run"]()
    with session_scope() as s:
        # A new file that the running job is reading
        s.execute(update(Document).where(Document.name == "notiz1.txt").values(status="processing", indexed_at=None))
        jobs.enqueue(s, kind="index.process_pending", dedupe_key=jobs.ALL)  # merged into the waiting one, if any
        job_id = s.scalar(text("UPDATE job SET status = 'running', lease_until = now() + interval '5 minutes' "
                               "WHERE kind = 'index.process_pending' AND status = 'queued' RETURNING id"))
    env["run"]()
    assert env["statuses"]()["notiz1.txt"] == "processing"
    with session_scope() as s:
        s.execute(text("UPDATE job SET status = 'dead' WHERE id = :id"), {"id": job_id})
    env["run"]()  # the sync puts it back, the reading job reads it
    assert env["statuses"]()["notiz1.txt"] == "indexed"
    assert env["calls"]["extract"] == ["Projekte/notiz1.txt"]
