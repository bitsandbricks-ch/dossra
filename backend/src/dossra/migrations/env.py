"""Alembic environment. Used by ``dossra migrate`` (core/schema.py) and by ``alembic revision --autogenerate``.

``dossra migrate`` passes its own connection in ``config.attributes["connection"]``. The ``alembic`` command line
has none, so a connection is opened from DOSSRA_DATABASE_URL.
"""

from __future__ import annotations

from alembic import context

from dossra.core.models import Base

target_metadata = Base.metadata


def run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_server_default=True)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    from dossra.core.db import get_engine

    with get_engine().connect() as conn:
        run(conn)
        conn.commit()
