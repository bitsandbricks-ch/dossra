"""File facts for the details panel: document.meta (author, program, page format, camera ...).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-22 06:40:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('document', sa.Column('meta', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"),
                                        nullable=False, comment='facts for the details panel, see extract/meta.py'))


def downgrade() -> None:
    op.drop_column('document', 'meta')
