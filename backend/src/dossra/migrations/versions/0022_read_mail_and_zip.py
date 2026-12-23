"""Read e-mails (.eml) and ZIP archives: files indexed before were found by name only, so they are read again.

The next "Neue Dateien indexieren" run (after the next sync) reads them. No schema change.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-22 07:20:00
"""

from __future__ import annotations

from alembic import op

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE document SET status = 'pending' WHERE ext IN ('eml', 'zip') AND status IN ('indexed', 'error')")


def downgrade() -> None:
    pass  # nothing to undo: the files are simply read again
