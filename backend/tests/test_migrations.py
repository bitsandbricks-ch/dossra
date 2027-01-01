"""Alembic migrations: a fresh install, an upgrade from a pre-Alembic install, and models that match the migrations.

Needs a throwaway database: DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test
Skipped when it is not set. Each test wipes the database.
"""

from __future__ import annotations

import os

import pytest
from conftest import reset_database

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")
if TEST_DB and not os.environ.get("CI") and not TEST_DB.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("DOSSRA_TEST_DATABASE_URL must name a database ending in _test: the tests wipe the database.")


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    yield get_engine()
    # A test may stop at an older revision: bring the database to the latest one, so create_all in other test files
    # doesn't add the newest tables behind Alembic's back (the next migrate would fail on them).
    from dossra.core.schema import migrate

    migrate()
    reset_engine()
    get_settings.cache_clear()


def current_revision(engine) -> str | None:
    from alembic.migration import MigrationContext

    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def head_revision() -> str:
    from alembic.script import ScriptDirectory

    from dossra.core.schema import alembic_config

    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def schema_differences(engine) -> list:
    """What `alembic revision --autogenerate` would put into a new migration. Empty when models and database agree."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from dossra.core.models import Base

    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_server_default": True})
        return compare_metadata(ctx, Base.metadata)


def test_fresh_install_creates_everything(engine):
    from sqlalchemy import inspect, select

    from dossra.core.db import session_scope
    from dossra.core.models import Base, Schedule
    from dossra.core.schema import migrate

    migrate()

    tables = set(inspect(engine).get_table_names())
    assert {t.name for t in Base.metadata.sorted_tables} <= tables
    assert current_revision(engine) == head_revision()
    with session_scope() as s:
        assert s.scalars(select(Schedule)).first() is not None  # system schedules seeded


def test_models_match_migrations(engine):
    """Fails when a model was changed without a migration. Fix: write one (docs/migrations.md)."""
    from dossra.core.schema import migrate

    migrate()
    assert schema_differences(engine) == []


def test_migrate_twice_is_harmless(engine):
    from dossra.core.schema import migrate

    migrate()
    migrate()
    assert current_revision(engine) == head_revision()


def test_upgrade_from_install_before_alembic_keeps_data(engine):
    """Offices that installed Dossra before Alembic have tables from create_all and no alembic_version table."""
    from alembic import command
    from sqlalchemy import select, text

    from dossra.core.db import session_scope
    from dossra.core.models import Project
    from dossra.core.schema import BASELINE, alembic_config, migrate

    # The tables create_all made back then are the baseline revision (not today's models): build them and forget
    # the revision.
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, BASELINE)
        conn.execute(text("DROP TABLE alembic_version"))
        # Plain SQL: today's Project model has columns (e.g. type) the baseline tables don't have yet.
        conn.execute(text("INSERT INTO project (id, number, name, status, visibility, tags, created_at) "
                          "VALUES (gen_random_uuid(), '1001', 'Beispielprojekt Schulhaus', 'aktiv', 'buero', '{}', "
                          "now())"))
    assert current_revision(engine) is None

    migrate()

    assert current_revision(engine) == head_revision()
    assert schema_differences(engine) == []
    with session_scope() as s:
        assert s.scalar(select(Project.name).where(Project.number == "1001")) == "Beispielprojekt Schulhaus"


def test_upgrade_from_baseline_runs_every_migration(engine):
    """An office on the first Alembic release gets every later migration, step by step, and ends at head."""
    from alembic import command

    from dossra.core.schema import BASELINE, alembic_config, migrate

    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, BASELINE)
    assert current_revision(engine) == BASELINE

    migrate()

    assert current_revision(engine) == head_revision()
    assert schema_differences(engine) == []


def test_0023_reads_ocr_images_again(engine):
    """Images read with OCR before 0023 go back to the queue so their OCR text leaves the index; scans stay."""
    from alembic import command
    from sqlalchemy import text

    from dossra.core.schema import alembic_config

    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0022")
        sid = conn.execute(text("INSERT INTO source (id, name, provider_id, settings, default_groups, ocr_enabled, "
                                "enabled, created_at) VALUES (gen_random_uuid(), 'NAS', 'local.folder', '{}', '{}', "
                                "true, true, now()) RETURNING id")).scalar()
        for name, ext, ocr in (("foto.jpg", "jpg", True), ("plan.png", "png", False), ("scan.pdf", "pdf", True)):
            conn.execute(text("INSERT INTO document (id, source_id, ref, rel_path, name, ext, size, mtime, groups, "
                              "status, ocr_used, page_count) VALUES (gen_random_uuid(), :sid, :n, :n, :n, :e, 1, now(), "
                              "'{}', 'indexed', :o, 1)"), {"sid": sid, "n": name, "e": ext, "o": ocr})
        command.upgrade(cfg, "0023")
        rows = dict(conn.execute(text("SELECT name, status FROM document")).all())
        assert conn.execute(text("SELECT ocr_images FROM source")).scalar() is False
    assert rows == {"foto.jpg": "pending", "plan.png": "indexed", "scan.pdf": "indexed"}
