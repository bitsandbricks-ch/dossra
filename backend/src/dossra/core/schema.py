"""``dossra migrate``: bring the database schema up to date, then (re)create the job claim function and the system
schedules.

The schema is managed with Alembic. Migrations live in ``src/dossra/migrations/versions``; how to write one is in
docs/migrations.md. Installs from before Alembic (tables made by ``create_all``, no ``alembic_version`` table) are
marked as being at the baseline revision first, then upgraded like any other install.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from .db import get_engine, session_scope
from .jobs import CLAIM_SQL
from .scheduler import seed_system_schedules

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
BASELINE = "0001"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


def migrate() -> None:
    engine = get_engine()
    cfg = alembic_config()
    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg.attributes["connection"] = conn
        if "alembic_version" not in tables and "app_user" in tables:
            # Created by create_all before Alembic: the tables already match the baseline.
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")
        conn.execute(text(CLAIM_SQL))
    with session_scope() as s:
        seed_system_schedules(s)
