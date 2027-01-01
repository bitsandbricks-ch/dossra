"""Tags on files: ``tag`` (the tree) and ``document_tag`` (which file has which tag).

Revision ID: 0024
Revises: 0023
Create Date: 2027-01-01 07:41:33.134215
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tag',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('parent_id', sa.UUID(), nullable=True, comment='None: at the top of the tree'),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['parent_id'], ['tag.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('uq_tag_parent_name', 'tag', ['parent_id', sa.literal_column('lower(name)')], unique=True,
                    postgresql_nulls_not_distinct=True)
    op.create_table(
        'document_tag',
        sa.Column('document_id', sa.UUID(), nullable=False),
        sa.Column('tag_id', sa.UUID(), nullable=False),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['document_id'], ['document.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tag_id'], ['tag.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('document_id', 'tag_id'),
    )
    op.create_index('ix_document_tag_tag_id', 'document_tag', ['tag_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_document_tag_tag_id', table_name='document_tag')
    op.drop_table('document_tag')
    op.drop_index('uq_tag_parent_name', table_name='tag')
    op.drop_table('tag')
