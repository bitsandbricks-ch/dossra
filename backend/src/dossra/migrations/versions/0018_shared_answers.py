"""Saved AI answers can be found by others: chat.shared, chat_answer.search_text and origin_id. Answers saved before
this have no search_text and are found once they are asked again.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-22 00:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat', sa.Column('shared', sa.Boolean(), server_default=sa.text('true'), nullable=False))
    op.add_column('chat_answer', sa.Column('search_text', sa.Text(), server_default='', nullable=False))
    op.add_column('chat_answer', sa.Column('origin_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_chat_answer_origin_id'), 'chat_answer', ['origin_id'], unique=False)
    op.create_foreign_key('chat_answer_origin_id_fkey', 'chat_answer', 'chat_answer', ['origin_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('chat_answer_origin_id_fkey', 'chat_answer', type_='foreignkey')
    op.drop_index(op.f('ix_chat_answer_origin_id'), table_name='chat_answer')
    op.drop_column('chat_answer', 'origin_id')
    op.drop_column('chat_answer', 'search_text')
    op.drop_column('chat', 'shared')
