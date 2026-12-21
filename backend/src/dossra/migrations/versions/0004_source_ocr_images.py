"""``source.ocr_images``: OCR for text in pictures, off by default. Images are indexed by their metadata (EXIF, IPTC,
GPS, size). Images that were read with OCR before are read again (status pending), so their OCR text leaves the
index; the next ``index.process_pending`` run does that.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 15:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

# extract.IMAGE_EXT when this migration was written (a migration must not change when the code does).
IMAGE_EXT = ('jpeg', 'jpg', 'png', 'tif', 'tiff')


def upgrade() -> None:
    op.add_column('source', sa.Column('ocr_images', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.execute(sa.text("UPDATE document SET status = 'pending' WHERE ocr_used AND ext IN :exts "
                       "AND status NOT IN ('pending', 'processing')")
               .bindparams(sa.bindparam('exts', expanding=True, value=list(IMAGE_EXT))))


def downgrade() -> None:
    op.drop_column('source', 'ocr_images')
