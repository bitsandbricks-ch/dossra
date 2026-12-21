"""Project type (Idee 22): which module parts a project shows. Projects that existed before get the type of the
office's preset (Architekturbüro -> architektur), so the pilot office sees no change.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-21 16:00:00
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

# Copy of modules/project_types.PRESET_TYPE at the time of this migration (migrations must not import app code).
PRESET_TYPE = {"architektur": "architektur", "ingenieur": "ingenieur", "it": "tech", "treuhand": "treuhand",
               "immobilien": "immobilien", "privat": "privat"}


def upgrade() -> None:
    op.add_column('project', sa.Column('type', sa.String(length=20), server_default='allgemein', nullable=False))
    bind = op.get_bind()
    raw = bind.execute(sa.text("SELECT value FROM app_setting WHERE key = 'features'")).scalar()
    value = raw if isinstance(raw, dict) else (json.loads(raw) if raw else {})
    # Nothing stored yet means the default preset, Architekturbüro.
    preset = value.get("preset") or "architektur"
    bind.execute(sa.text("UPDATE project SET type = :t"), {"t": PRESET_TYPE.get(preset, "allgemein")})


def downgrade() -> None:
    op.drop_column('project', 'type')
