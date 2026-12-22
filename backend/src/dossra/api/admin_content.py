"""System › Datenquellen › <Quelle> › Inhalt (board "Idee 5"): what Dossra holds of one source, folder by folder, and
for each file whether its text is in the index and, if not, why, in plain German.

Like the folder browser it is filtered by the admin's own NAS groups and leaves out member-only project folders they
are not in (admins do not bypass the NAS). Files they cannot see are only counted, never named.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.orm import Session

from ..core.access import norm_prefix
from ..core.auth import Principal
from ..core.models import Document, Source
from ..modules import projects as proj
from ..modules.source_status import KNOWN
from .deps import DB, admin

router = APIRouter(prefix="/api/admin/sources", tags=["admin"])

PAGE = 50
WAITING = ("pending", "processing", "meta")

# State of a file: "indexed" (text in the index), "names" (only name and data: no text), "waiting", "problem".
STATE = case(
    (Document.status.in_(WAITING), "waiting"),
    (Document.status == "error", "problem"),
    (and_(Document.status == "indexed", Document.page_count == 0), "names"),
    else_="indexed",
)
FILTERS = {"probleme": "problem", "wartet": "waiting", "nurname": "names", "index": "indexed"}

# Error text of a file -> a short label. First match wins; lower case.
PROBLEMS: tuple[tuple[str, str], ...] = (
    (r"passwort.?geschützt|mit passwort|password.?protected|encrypted|verschlüsselt", "Passwortgeschützt"),
    (r"zu gross|too large|grenze", "Zu gross"),
    (r"beschädigt|damaged|corrupt|kaputt|eof|not a zip|invalid|cannot open|nicht geöffnet", "Datei beschädigt"),
    (r"zeitüberschreitung|timeout|timed out", "Zeitüberschreitung"),
    (r"lesen fehlgeschlagen|nas|smb", "NAS-Fehler beim Lesen"),
)


def state_of(d: Document) -> dict:
    """``{"state": ..., "label": ..., "detail": ...}`` for one file."""
    if d.status in WAITING:
        return {"state": "waiting", "label": "Wartet", "detail": "Wird noch gelesen"}
    if d.status == "error":
        low = (d.error or "").lower()
        # Errors of the connection (no password stored, wrong login, share gone) say what to do with the source.
        known = next((k for k in KNOWN if re.search(k[0], low)), None)
        if known:
            return {"state": "problem", "label": "NAS-Fehler beim Lesen", "detail": known[2] or known[1]}
        label = next((lab for pat, lab in PROBLEMS if re.search(pat, low)), "Nicht lesbar")
        return {"state": "problem", "label": label, "detail": d.error or "Kein Grund angegeben"}
    if d.page_count == 0:
        label = "Kein Text gefunden" if d.ext in ("pdf", "jpg", "jpeg", "png", "tif", "tiff") else "Nur Name und Daten"
        return {"state": "names", "label": label, "detail": d.error or "Nur Name, Ordner und Datum sind durchsuchbar"}
    pages = f"{d.page_count} {'Seite' if d.page_count == 1 else 'Seiten'}"
    return {"state": "indexed", "label": "Im Index · OCR" if d.ocr_used else "Im Index",
            "detail": f"{pages} · Text per OCR erkannt" if d.ocr_used else f"{pages} · Text gelesen"}


def _source(s: Session, sid: uuid.UUID) -> Source:
    src = s.get(Source, sid)
    if src is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    return src


def _children(s: Session, base: Select, pre: str) -> list[dict]:
    """Subfolders directly below ``pre`` with their file and problem counts, from the visible documents."""
    sub = base.subquery()
    rest = func.substr(sub.c.rel_path, len(pre) + 2) if pre else sub.c.rel_path
    child = func.split_part(rest, "/", 1).label("child")
    rows = s.execute(select(child, func.count(), func.count().filter(sub.c.status == "error"), func.max(sub.c.mtime))
                     .where(rest.like("%/%")).group_by(child).order_by(child)).all()
    return [{"name": n, "path": f"{pre}/{n}" if pre else n, "files": f, "problems": e,
             "modified": m.isoformat() if m else None} for n, f, e, m in rows if n]


@router.get("/{sid}/content")
def content(sid: uuid.UUID, pfad: str = Query("", max_length=2000), zustand: str = "alle", typ: str = "",
            geaendert: int = Query(0, ge=0, le=3650), name: str = Query("", max_length=200),
            offset: int = Query(0, ge=0), s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Counts for the whole source, the tree down to ``pfad`` and one page of files directly in it. With a filter set
    (zustand, typ, geaendert, name) the files come from the subfolders too, so "Probleme" lists every problem below."""
    src = _source(s, sid)
    path = norm_prefix(pfad)
    hidden = proj.hidden_folders(s, p, sid)
    whole = proj.visible_docs(p, sid, "", hidden).subquery()
    counts = dict(s.execute(select(STATE.label("st"), func.count()).where(Document.id.in_(select(whole.c.id)))
                            .group_by("st")).all())
    total_all = s.scalar(select(func.count()).select_from(Document).where(Document.source_id == sid)) or 0
    seen = sum(counts.values())
    folders = s.scalar(select(func.count(func.distinct(func.regexp_replace(whole.c.rel_path, "/[^/]*$", ""))))
                       .where(whole.c.rel_path.like("%/%"))) or 0

    levels = []
    parts = path.split("/") if path else []
    for i in range(len(parts) + 1):
        at = "/".join(parts[:i])
        levels.append({"path": at, "folders": _children(s, proj.visible_docs(p, sid, at, hidden), at)})

    deep = zustand in FILTERS or bool(typ.strip()) or bool(geaendert) or bool(name.strip())
    q = proj.visible_docs(p, sid, path, hidden)
    if not deep:
        q = q.where(Document.rel_path.not_like(proj.like_under(path) + "/%", escape="\\") if path
                    else Document.rel_path.not_like("%/%"))
    if zustand in FILTERS:
        q = q.where(STATE == FILTERS[zustand])
    exts = [e.strip().lower().lstrip(".") for e in typ.split(",") if e.strip()]
    if exts:
        q = q.where(Document.ext.in_(exts))
    if geaendert:
        q = q.where(Document.mtime >= datetime.now(UTC) - timedelta(days=geaendert))
    if name.strip():
        q = q.where(Document.name.ilike(f"%{name.strip().replace('%', '').replace('_', '')}%"))
    in_folder = s.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list(s.scalars(q.order_by(Document.rel_path if deep else Document.name).offset(offset).limit(PAGE)))
    cut = len(path) + 1 if path else 0
    ext_rows = s.execute(select(Document.ext, func.count()).where(Document.id.in_(select(whole.c.id)), Document.ext != "")
                         .group_by(Document.ext).order_by(func.count().desc()).limit(20)).all()

    return {
        "source": {"id": str(src.id), "name": src.name},
        "path": path,
        "totals": {"files": seen, "indexed": counts.get("indexed", 0), "waiting": counts.get("waiting", 0),
                   "names": counts.get("names", 0), "problems": counts.get("problem", 0), "folders": folders,
                   "hidden": max(total_all - seen, 0)},
        "types": [{"ext": e, "files": n} for e, n in ext_rows],
        "levels": levels,
        "files": [{"id": str(d.id), "name": d.name, "ext": d.ext, "size": d.size, "modified": d.mtime.isoformat(),
                   "folder": d.rel_path[cut:].rpartition("/")[0], **state_of(d)} for d in rows],
        "deep": deep,
        "in_folder": in_folder,
        "offset": offset,
        "more": offset + len(rows) < in_folder,
    }
