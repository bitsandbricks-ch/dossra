"""``dossra migrate``: create tables, the job claim function and the system schedules.

A PoC shortcut: tables are created from the models (idempotent). Alembic migrations replace this before the first
office upgrades from one release to the next.
"""

from __future__ import annotations

from sqlalchemy import text

from .db import get_engine, session_scope
from .jobs import CLAIM_SQL
from .models import Base
from .scheduler import seed_system_schedules


def migrate() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(CLAIM_SQL))
    with session_scope() as s:
        seed_system_schedules(s)
