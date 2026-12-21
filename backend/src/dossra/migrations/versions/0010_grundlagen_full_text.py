"""Grundlagen full text: an entry can keep its text in the index ("Volltext im Index"), with a licence note.
The text is stored per page in the new table norm_page.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-21 16:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('norm', sa.Column('text_indexed', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('norm', sa.Column('licence_note', sa.Text(), nullable=True))
    op.add_column('norm', sa.Column('text_status', sa.String(length=20), nullable=True,
                                    comment='wartet | geladen | fehler'))
    op.add_column('norm', sa.Column('text_error', sa.String(length=500), nullable=True))
    op.add_column('norm', sa.Column('text_pages', sa.Integer(), server_default=sa.text('0'), nullable=False))
    op.add_column('norm', sa.Column('text_loaded_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        'norm_page',
        sa.Column('norm_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('norm.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('page_no', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(length=100), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('norm_id', 'page_no'),
    )


def downgrade() -> None:
    op.drop_table('norm_page')
    for c in ('text_loaded_at', 'text_pages', 'text_error', 'text_status', 'licence_note', 'text_indexed'):
        op.drop_column('norm', c)
