"""Shared test setup. Tests run as a development install (DOSSRA_ENV=development): no licence key is needed to
index, and development licence keys are accepted. tests/test_licence.py switches to production where it needs to."""

import os

os.environ.setdefault("DOSSRA_ENV", "development")


def reset_database(engine) -> None:
    """Empty the test database completely: every table, the job claim function and Alembic's version table, so the
    next ``migrate()`` starts from a fresh install."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
