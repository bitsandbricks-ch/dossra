"""Shared test setup. Tests run as a development install (DOSSRA_ENV=development): no licence key is needed to
index, and development licence keys are accepted. tests/test_licence.py switches to production where it needs to."""

import os

import pytest

os.environ.setdefault("DOSSRA_ENV", "development")


@pytest.fixture(autouse=True)
def _fresh_index():
    """Every test gets its own search index. The index is a process-wide singleton (search.index.get_index); without
    this, the first test's index stayed open for the whole run, so files from earlier tests (whose database rows were
    gone) showed up in later searches and made tests pass or fail by run order."""
    from dossra.core.config import get_settings
    from dossra.search.index import reset_index

    reset_index()
    get_settings.cache_clear()
    yield
    reset_index()
    get_settings.cache_clear()


def reset_database(engine) -> None:
    """Empty the test database completely: every table, the job claim function and Alembic's version table, so the
    next ``migrate()`` starts from a fresh install."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
