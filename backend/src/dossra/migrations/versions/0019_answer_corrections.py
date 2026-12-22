"""Corrected AI answers: chat_answer.doubted_at and the earlier versions of an answer.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-22 01:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_answer', sa.Column('doubted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        'answer_version',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('answer_id', sa.UUID(), nullable=False),
        sa.Column('answer', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['answer_id'], ['chat_answer.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_answer_version_answer_id'), 'answer_version', ['answer_id'], unique=False)


def downgrade() -> None:
    op.drop_table('answer_version')
    op.drop_column('chat_answer', 'doubted_at')
