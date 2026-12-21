"""Grundlagen (Idee 14): norm entries get a pack, a full-text link or office file, a deadline, and the status
"wird ersetzt". Existing entries are sorted into a pack by their number (SN, EN, ISO, DIN: Technik; SR: Recht CH;
everything else: Bau CH).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-21 15:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('norm', sa.Column('pack', sa.String(length=20), server_default='bau_ch', nullable=False))
    op.add_column('norm', sa.Column('full_text_url', sa.String(length=1000), nullable=True))
    op.add_column('norm', sa.Column('file_path', sa.String(length=1000), nullable=True,
                                    comment="Path of the office's own file, e.g. a contract"))
    op.add_column('norm', sa.Column('deadline', sa.Date(), nullable=True,
                                    comment='Contracts: last day to give notice or act'))
    op.execute("UPDATE norm SET pack = 'technik' WHERE code ~* '^(SN|EN|ISO|DIN)[ -]'")
    op.execute("UPDATE norm SET pack = 'recht_ch' WHERE code ~* '^SR '")
    op.drop_constraint('ck_norm_status', 'norm', type_='check')
    op.create_check_constraint('ck_norm_status', 'norm',
                               "status IN ('gültig', 'wird ersetzt', 'ersetzt', 'zurückgezogen', 'Entwurf')")
    op.create_check_constraint('ck_norm_pack', 'norm',
                               "pack IN ('bau_ch', 'recht_ch', 'technik', 'eu_recht', 'eigene', 'vertraege')")


def downgrade() -> None:
    op.drop_constraint('ck_norm_pack', 'norm', type_='check')
    op.drop_constraint('ck_norm_status', 'norm', type_='check')
    op.execute("UPDATE norm SET status = 'gültig' WHERE status = 'wird ersetzt'")
    op.create_check_constraint('ck_norm_status', 'norm', "status IN ('gültig', 'ersetzt', 'zurückgezogen', 'Entwurf')")
    op.drop_column('norm', 'deadline')
    op.drop_column('norm', 'file_path')
    op.drop_column('norm', 'full_text_url')
    op.drop_column('norm', 'pack')
