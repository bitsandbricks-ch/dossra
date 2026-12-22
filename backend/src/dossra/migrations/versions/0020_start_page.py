"""Start page (Idee 3): file_visit (Zuletzt geöffnet) and saved_search_seen ("neu" on saved searches).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-22 07:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'file_visit',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('document_id', sa.UUID(), nullable=False),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['document_id'], ['document.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'document_id'),
    )
    op.create_table(
        'saved_search_seen',
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('saved_search_id', sa.UUID(), nullable=False),
        sa.Column('seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['saved_search_id'], ['saved_search.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'saved_search_id'),
    )


def downgrade() -> None:
    op.drop_table('saved_search_seen')
    op.drop_table('file_visit')
