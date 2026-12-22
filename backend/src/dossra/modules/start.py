"""Start page (board "Start", Idee 3): what the person searched, opened and saved, what is new, and their projects.

Everything here is counted with the person's own NAS groups and without the folders of member-only projects they are
not in, the same as a search. A file the person cannot see is never named and never counted.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import and_, exists, func, not_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.access import EVERYONE, norm_prefix
from ..core.auth import Principal
from ..core.models import (
    DOC_INDEXED,
    Alert,
    Document,
    DocumentPage,
    FileVisit,
    Project,
    ProjectFolder,
    ProjectMember,
    SavedSearch,
    SavedSearchSeen,
)
from . import files
from . import projects as proj
from . import saved_searches as saved

# "Neu" on the Start page: files that arrived or changed in the last seven days.
NEW_DAYS = 7
# Scans come as PDF or TIFF. One of these with no text at all needs a look (photos without text are normal).
SCAN_EXTS = ("pdf", "tif", "tiff")
OPENED_MAX = 5
SAVED_MAX = 4
PROJECTS_MAX = 3


def remember_visit(s: Session, p: Principal, doc_id: uuid.UUID, now: datetime) -> None:
    """The file page was opened: newest visit wins, one row per person and file."""
    s.execute(insert(FileVisit).values(user_id=p.id, document_id=doc_id, opened_at=now).on_conflict_do_update(
        index_elements=["user_id", "document_id"], set_={"opened_at": now}))


def mark_seen(s: Session, p: Principal, saved_id: uuid.UUID, now: datetime) -> None:
    """The saved search was opened: its "neu" count starts again from now."""
    s.execute(insert(SavedSearchSeen).values(user_id=p.id, saved_search_id=saved_id, seen_at=now).on_conflict_do_update(
        index_elements=["user_id", "saved_search_id"], set_={"seen_at": now}))


def visible(s: Session, p: Principal):
    """SQL condition: documents this person may see (NAS groups, minus folders of member-only projects)."""
    conds = [Document.groups.overlap(list(p.nas_groups) + [EVERYONE])]
    numbers = proj.hidden_numbers(s, p)
    if numbers:
        rows = s.execute(select(ProjectFolder.source_id, ProjectFolder.path_prefix)
                         .join(Project, Project.id == ProjectFolder.project_id)
                         .where(func.lower(Project.number).in_(numbers))).all()
        for sid, prefix in rows:
            conds.append(not_(and_(Document.source_id == sid, _under(prefix))))
    return and_(*conds)


def _under(prefix: str):
    pre = norm_prefix(prefix)
    if not pre:
        return Document.id.is_not(None)
    return or_(Document.rel_path.like(proj.like_under(pre), escape="\\"), Document.rel_path == pre)


def _fresh(since: datetime):
    """New or changed since ``since``: first seen by Dossra, or changed on the NAS."""
    return or_(Document.created_at > since, Document.mtime > since)


def _project_docs(s: Session, project_id: uuid.UUID):
    """SQL condition: documents under the project's linked folders (False if it has none)."""
    folders = s.execute(select(ProjectFolder.source_id, ProjectFolder.path_prefix)
                        .where(ProjectFolder.project_id == project_id)).all()
    if not folders:
        return None
    return or_(*[and_(Document.source_id == sid, _under(prefix)) for sid, prefix in folders])


def _folder(path: str) -> str:
    """Last folder of a path: "2205/03_Bauprojekt/x.pdf" -> "03_Bauprojekt"."""
    parts = path.split("/")[:-1]
    return parts[-1] if parts else ""


def opened(s: Session, p: Principal, see) -> list[dict]:
    rows = s.execute(select(Document, FileVisit.opened_at).join(FileVisit, FileVisit.document_id == Document.id)
                     .where(FileVisit.user_id == p.id, see).order_by(FileVisit.opened_at.desc()).limit(OPENED_MAX)).all()
    out = []
    for d, at in rows:
        pr = files.project_of(s, p, d)
        out.append({"id": str(d.id), "name": d.name, "title": d.title, "ext": d.ext, "folder": _folder(d.rel_path),
                    "project": {"id": str(pr.id), "number": pr.number} if pr else None, "opened": at.isoformat()})
    return out


def saved_cards(s: Session, p: Principal, run: Callable[[SavedSearch], list[str]]) -> list[dict]:
    """The person's own saved searches first, then shared ones. ``new``: files in the results that are new or changed
    since the person last opened the search (None before the first time)."""
    rows = list(s.scalars(saved.visible_query(p).order_by(SavedSearch.owner_id != p.id, SavedSearch.updated_at.desc())
                          .limit(SAVED_MAX)))
    seen = dict(s.execute(select(SavedSearchSeen.saved_search_id, SavedSearchSeen.seen_at).where(
        SavedSearchSeen.user_id == p.id, SavedSearchSeen.saved_search_id.in_([x.id for x in rows]))).all()) if rows else {}
    out = []
    for x in rows:
        new = None
        if x.id in seen:
            ids = [uuid.UUID(i) for i in run(x)]
            new = s.scalar(select(func.count()).select_from(Document).where(
                Document.id.in_(ids), _fresh(seen[x.id]))) if ids else 0
        pr = s.get(Project, x.project_id) if x.project_id else None
        out.append({"id": str(x.id), "name": x.name, "query": x.query, "types": x.types, "scope": x.scope,
                    "group_name": x.group_name,
                    "project": {"id": str(pr.id), "number": pr.number, "name": pr.name} if pr else None,
                    "mine": x.owner_id == p.id, "new": new})
    return out


def news(s: Session, p: Principal, see, now: datetime, mine: list[uuid.UUID]) -> dict:
    """Meldungen: open alerts, new files this week (and how many in the person's projects), scans without text."""
    since = now - timedelta(days=NEW_DAYS)
    alerts = s.scalars(select(Alert).where(Alert.resolved_at.is_(None)).order_by(Alert.created_at.desc()).limit(3))
    new_total = s.scalar(select(func.count()).select_from(Document).where(see, _fresh(since))) or 0
    in_mine = 0
    conds = [c for c in (_project_docs(s, pid) for pid in mine) if c is not None]
    if conds and new_total:
        in_mine = s.scalar(select(func.count()).select_from(Document).where(see, _fresh(since), or_(*conds))) or 0
    has_text = exists().where(DocumentPage.document_id == Document.id, func.length(func.trim(DocumentPage.text)) > 0)
    scans = s.execute(select(Document.id, Document.rel_path).where(
        see, Document.status == DOC_INDEXED, func.lower(Document.ext).in_(SCAN_EXTS), ~has_text)
        .order_by(Document.mtime.desc())).all()
    folders: list[str] = []
    for _, path in scans:
        f = _folder(path)
        if f and f not in folders:
            folders.append(f)
    return {
        "alerts": [{"id": str(a.id), "title": a.title, "kind": a.kind, "created": a.created_at.isoformat()} for a in alerts],
        "new_files": new_total, "new_in_mine": in_mine,
        "scans_without_text": len(scans), "scan_folders": folders[:2],
        "first_scan": str(scans[0][0]) if scans else None,
    }


def my_projects(s: Session, p: Principal) -> list[Project]:
    """Active projects the person works on; with none, the newest active projects they may see."""
    member = select(ProjectMember.project_id).where(ProjectMember.user_id == p.id)
    base = proj.visible_query(p).where(Project.status == "aktiv")
    rows = list(s.scalars(base.where(Project.id.in_(member)).order_by(Project.number.desc()).limit(PROJECTS_MAX)))
    return rows or list(s.scalars(base.order_by(Project.number.desc()).limit(PROJECTS_MAX)))


def project_cards(s: Session, see, now: datetime, rows: list[Project]) -> list[dict]:
    since = now - timedelta(days=NEW_DAYS)
    out = []
    for pr in rows:
        cond = _project_docs(s, pr.id)
        new = s.scalar(select(func.count()).select_from(Document).where(see, _fresh(since), cond)) if cond is not None else 0
        out.append({"id": str(pr.id), "number": pr.number, "name": pr.name, "phase": pr.phase, "new": new or 0})
    return out


def start(s: Session, p: Principal, now: datetime, run: Callable[[SavedSearch], list[str]]) -> dict:
    see = visible(s, p)
    projects = my_projects(s, p)
    member = set(s.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == p.id)))
    return {
        "name": p.name.split()[0] if p.name.strip() else "",
        "files": s.scalar(select(func.count()).select_from(Document).where(see)) or 0,
        "projects_total": s.scalar(select(func.count()).select_from(proj.visible_query(p).subquery())) or 0,
        "opened": opened(s, p, see),
        "saved": saved_cards(s, p, run),
        "news": news(s, p, see, now, [x.id for x in projects if x.id in member]),
        "projects": project_cards(s, see, now, projects),
    }
