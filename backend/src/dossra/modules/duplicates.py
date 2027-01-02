"""Files with identical content: the same SHA-256 hash (``document.sha256``), whatever they are called and wherever
they are. Used by search (one hit per content, "4 Kopien") and by System › Doppelte Dateien (api/admin_duplicates.py).
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.access import EVERYONE
from ..core.auth import Principal
from ..core.models import NO_HASH, Document


def hashed():
    """Conditions for files whose content can be compared. Empty files are left out: they all have the same hash."""
    return Document.sha256.is_not(None), Document.sha256 != NO_HASH, Document.size > 0


def copies_of(s: Session, p: Principal, ids: list[str]) -> dict[str, str]:
    """Which of these files are copies of another one of them: {copy id: original id}, oldest copy first. The original
    is the oldest file, on a tie the one with the shorter path. Only files this person may see count, by the groups in
    the database, so a visible file is never folded into one they can't open."""
    if not ids:
        return {}
    rows = s.execute(select(Document.id, Document.sha256)
                     .where(Document.id.in_([uuid.UUID(i) for i in ids]), *hashed(),
                            Document.groups.overlap(list(p.nas_groups) + [EVERYONE]))
                     .order_by(Document.mtime, func.length(Document.rel_path), Document.rel_path))
    originals: dict[str, str] = {}
    out: dict[str, str] = {}
    for doc_id, sha256 in rows:
        original = originals.setdefault(sha256, str(doc_id))
        if original != str(doc_id):
            out[str(doc_id)] = original
    return out
