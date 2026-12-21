"""Grundlagen packs "audit" (Audit und Managementsysteme) and "it" (IT und Informationssicherheit).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-21 23:50:00
"""

from __future__ import annotations

from alembic import op

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None

OLD = "pack IN ('bau_ch', 'recht_ch', 'technik', 'eu_recht', 'eigene', 'vertraege')"
NEW = "pack IN ('bau_ch', 'recht_ch', 'technik', 'eu_recht', 'audit', 'it', 'eigene', 'vertraege')"


def upgrade() -> None:
    op.drop_constraint('ck_norm_pack', 'norm', type_='check')
    op.create_check_constraint('ck_norm_pack', 'norm', NEW)


def downgrade() -> None:
    op.execute("UPDATE norm SET pack = 'technik' WHERE pack IN ('audit', 'it')")
    op.drop_constraint('ck_norm_pack', 'norm', type_='check')
    op.create_check_constraint('ck_norm_pack', 'norm', OLD)
