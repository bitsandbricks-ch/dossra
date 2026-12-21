"""Watches know where a change is found (Fedlex, EUR-Lex, a news feed or a page), whether Dossra added them for a
Grundlagen entry, and the newest version seen. Existing watches stay page watches, except Fedlex and EUR-Lex links,
which switch to their law source (their next check sets the version without an alert).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-21 16:40:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('watch', sa.Column('source', sa.String(length=20), server_default='seite', nullable=False))
    op.add_column('watch', sa.Column('auto', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('watch', sa.Column('last_version', sa.String(length=60), nullable=True))
    op.execute("UPDATE watch SET source = 'fedlex' WHERE url ~* 'fedlex(\\.data)?\\.admin\\.ch/eli/cc/'")
    op.execute("UPDATE watch SET source = 'eurlex' WHERE url ~* 'eur-lex\\.europa\\.eu/(eli/|.*celex)'")


def downgrade() -> None:
    op.drop_column('watch', 'last_version')
    op.drop_column('watch', 'auto')
    op.drop_column('watch', 'source')
