"""Admin API for System › Doppelte Dateien (/admin/doppelte, board "Idee 11").

Files count as duplicates when their content is identical: the same SHA-256 hash (``document.sha256``), whatever
they are called and wherever they are. In each group the oldest file (by modification time) is the original, the
others are copies; the copies take ``size * (count - 1)`` bytes twice.

Dossra never deletes anything here: the page only shows the copies. The office decides on the NAS.

Permissions: a person sees only the files their NAS groups allow, like everywhere else. A copy they can't see is not
listed and not counted, so a group with only one visible file doesn't appear at all.
"""

from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit, jobs
from ..core.access import EVERYONE, under
from ..core.auth import Principal
from ..core.models import NO_HASH, Document, Job, Project, ProjectFolder, Source
from .deps import DB, admin

router = APIRouter(prefix="/api/admin", tags=["admin"])

SORTS = ("platz", "anzahl", "name")
MAX_LIMIT = 500


@dataclass
class Copy:
    id: uuid.UUID
    source_id: uuid.UUID
    source: str
    path: str
    size: int
    mtime: datetime
    ext: str
    name: str
    open_url: str | None


@dataclass
class Group:
    sha256: str
    files: list[Copy] = field(default_factory=list)

    @property
    def original(self) -> Copy:
        return self.files[0]

    @property
    def size(self) -> int:
        return self.original.size

    @property
    def wasted(self) -> int:
        return self.size * (len(self.files) - 1)


def _visible(p: Principal):
    return Document.groups.overlap(list(p.nas_groups) + [EVERYONE])


def _hashed():
    return Document.sha256.is_not(None), Document.sha256 != NO_HASH, Document.size > 0


def find_groups(s: Session, p: Principal) -> list[Group]:
    """Every group of two or more visible files with the same content, original first (oldest, then shortest
    path), groups by wasted space, largest first."""
    visible = _visible(p)
    dup = (select(Document.sha256).where(visible, *_hashed()).group_by(Document.sha256)
           .having(func.count() > 1))
    rows = s.execute(select(Document.id, Document.source_id, Source.name, Document.rel_path, Document.size,
                            Document.mtime, Document.ext, Document.name, Document.open_url, Document.sha256)
                     .join(Source, Source.id == Document.source_id)
                     .where(visible, Document.sha256.in_(dup))).all()
    groups: dict[str, Group] = {}
    for r in rows:
        groups.setdefault(r.sha256, Group(r.sha256)).files.append(Copy(*r[:9]))
    for g in groups.values():
        g.files.sort(key=lambda c: (c.mtime, len(c.path), c.path))
    return sorted(groups.values(), key=lambda g: (-g.wasted, g.original.name.lower()))


def _project_folders(s: Session, project_id: uuid.UUID | None) -> list[tuple[uuid.UUID, str]]:
    if project_id is None:
        return []
    return [(f.source_id, f.path_prefix) for f in
            s.scalars(select(ProjectFolder).where(ProjectFolder.project_id == project_id))]


def apply_filters(s: Session, groups: list[Group], source: uuid.UUID | None, min_mb: float | None,
                  ext: list[str], project: uuid.UUID | None, sort: str) -> list[Group]:
    """A group stays when one of its files matches the source and project filter; size and type are the same for
    every file in a group (same content)."""
    folders = _project_folders(s, project)
    out = []
    for g in groups:
        if min_mb and g.size < min_mb * 1024 * 1024:
            continue
        if ext and g.original.ext.lower() not in ext:
            continue
        if source and not any(c.source_id == source for c in g.files):
            continue
        if project and not any(c.source_id == sid and under(c.path, pre) for c in g.files for sid, pre in folders):
            continue
        out.append(g)
    if sort == "anzahl":
        out.sort(key=lambda g: (-len(g.files), -g.wasted))
    elif sort == "name":
        out.sort(key=lambda g: g.original.name.lower())
    return out


def _copy(c: Copy, original: bool) -> dict:
    return {"id": str(c.id), "source": c.source, "path": c.path, "name": c.name, "modified": c.mtime.isoformat(),
            "open_url": c.open_url, "original": original}


def _group(g: Group) -> dict:
    return {"sha256": g.sha256, "name": g.original.name, "ext": g.original.ext, "size": g.size,
            "count": len(g.files), "wasted": g.wasted,
            "files": [_copy(c, i == 0) for i, c in enumerate(g.files)]}


def _params(source: uuid.UUID | None = None, min_mb: float | None = Query(None, ge=0),
            typ: str | None = None, projekt: uuid.UUID | None = None,
            sort: str = Query("platz", pattern="^(platz|anzahl|name)$")) -> dict:
    ext = [e.strip().lower().lstrip(".") for e in (typ or "").split(",") if e.strip()]
    return {"source": source, "min_mb": min_mb, "ext": ext, "project": projekt, "sort": sort}


@router.get("/duplicates")
def list_duplicates(f: dict = Depends(_params), limit: int = Query(50, ge=1, le=MAX_LIMIT),
                    offset: int = Query(0, ge=0), s: Session = DB, p: Principal = Depends(admin)) -> dict:
    visible = _visible(p)
    all_groups = find_groups(s, p)
    groups = apply_filters(s, all_groups, **f)
    archive = int(s.scalar(select(func.coalesce(func.sum(Document.size), 0)).where(visible)) or 0)
    wasted = sum(g.wasted for g in groups)
    missing = s.scalar(select(func.count()).where(visible, Document.sha256.is_(None), Document.size > 0)) or 0
    hashing = s.scalar(select(func.count()).where(Job.kind == "index.hash_missing",
                                                  Job.status.in_(("queued", "running")))) or 0
    used = {c.source_id for g in all_groups for c in g.files}
    return {
        "totals": {"groups": len(groups), "extra_files": sum(len(g.files) - 1 for g in groups),
                   "wasted": wasted, "archive": archive, "share": wasted / archive if archive else 0},
        "missing_hash": missing, "hashing": hashing > 0,
        "groups": [_group(g) for g in groups[offset:offset + limit]],
        "options": {
            "sources": [{"id": str(i), "name": n} for i, n in
                        s.execute(select(Source.id, Source.name).where(Source.id.in_(used)).order_by(Source.name))]
            if used else [],
            "types": sorted({g.original.ext.lower() for g in all_groups if g.original.ext}),
            "projects": [{"id": str(x.id), "number": x.number, "name": x.name} for x in s.scalars(
                select(Project).where(select(ProjectFolder.id).where(ProjectFolder.project_id == Project.id)
                                      .exists()).order_by(Project.number.desc()))],
        },
    }


@router.get("/duplicates.csv")
def export_duplicates(f: dict = Depends(_params), s: Session = DB, p: Principal = Depends(admin)) -> Response:
    """The list for Excel: one row per file, the original first in each group. Semicolons and a byte-order mark,
    so Excel on a Swiss Mac or PC opens it with umlauts and columns right."""
    groups = apply_filters(s, find_groups(s, p), **f)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Gruppe", "Rolle", "Quelle", "Pfad", "Grösse (Bytes)", "Geändert", "Doppelt belegt (Bytes)",
                "SHA-256"])
    for n, g in enumerate(groups, 1):
        for i, c in enumerate(g.files):
            w.writerow([n, "Original" if i == 0 else "Kopie", c.source, c.path, c.size,
                        c.mtime.strftime("%d.%m.%Y %H:%M"), g.wasted if i == 0 else "", g.sha256])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="doppelte-dateien.csv"'})


@router.post("/duplicates/hash")
def hash_now(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Compute the missing hashes now instead of after the next indexing run."""
    jid = jobs.enqueue(s, kind="index.hash_missing", actor_id=str(p.id), dedupe_key=jobs.ALL)
    audit.record(s, p.id, "duplicates.hash")
    return {"queued": True, "job_id": str(jid) if jid else None}
