"""Grundlagen: the office's own PDF uploaded in Dossra (norm.upload_name), and full text from a NAS file or folder
with the file each page came from (norm_page.document_id), so every page keeps that file's NAS groups.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-21 20:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('norm', sa.Column('upload_name', sa.String(length=300), nullable=True,
                                    comment='Original file name of the uploaded PDF'))
    op.alter_column('norm', 'file_path', existing_type=sa.String(length=1000),
                    comment='Path of a file or folder on the NAS, e.g. a contract',
                    existing_comment="Path of the office's own file, e.g. a contract")
    op.add_column('norm_page', sa.Column('document_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key('norm_page_document_id_fkey', 'norm_page', 'document', ['document_id'], ['id'],
                          ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('norm_page_document_id_fkey', 'norm_page', type_='foreignkey')
    op.drop_column('norm_page', 'document_id')
    op.alter_column('norm', 'file_path', existing_type=sa.String(length=1000),
                    comment="Path of the office's own file, e.g. a contract")
    op.drop_column('norm', 'upload_name')
