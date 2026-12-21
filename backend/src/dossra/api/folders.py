"""Folder browser (Idee 7): walk through a source folder by folder, as the office knows it from the NAS.

Everything here is built from the database, filtered by the person's NAS groups (admins included) and without the
folders of member-only projects they are not in. A folder only shows up if it holds a file the person may see, and
counts only count such files, so the browser never reveals a locked folder, not even by its name.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.access import norm_prefix, under
from ..core.auth import Principal
from ..core.models import Document, Project, ProjectFolder, Source
from ..modules import projects as proj
from .deps import DB, principal

router = APIRouter(prefix="/api/folders", tags=["folders"])

MAX_FILES = 1000


@router.get("")
def sources(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """The sources this person can see a file in, each with its visible file count: the top of the browser."""
    out = []
    for src in proj.visible_sources(s, p):
        n = _count(s, p, src.id, "", proj.hidden_folders(s, p, src.id))
        if n:
            out.append({"id": str(src.id), "name": src.name, "files": n})
    return {"sources": out}


def _count(s: Session, p: Principal, source_id: uuid.UUID, path: str, hidden: list[str]) -> int:
    return s.scalar(select(func.count()).select_from(proj.visible_docs(p, source_id, path, hidden).subquery())) or 0


def _note(d: Document) -> str | None:
    """Why a file's text is not searchable, in the office's words; None when it is."""
    if d.status == "indexed":
        return None
    if d.status in ("pending", "processing"):
        return "Wird noch gelesen"
    if d.status == "meta":
        return "Nur Name durchsuchbar"
    return d.error or "Kein Text in der Datei"


@router.get("/{source_id}")
def folder(source_id: uuid.UUID, pfad: str = Query("", max_length=2000), s: Session = DB,
           p: Principal = Depends(principal)) -> dict:
    """One folder: the way down to it (each level with its subfolders, for the tree), and the files in it."""
    src = s.get(Source, source_id)
    path = norm_prefix(pfad)
    hidden = proj.hidden_folders(s, p, source_id)
    if any(under(path, h) for h in hidden):
        raise HTTPException(404, "Ordner nicht gefunden.")
    # Unknown, empty or locked: the same 404, so nobody learns that a folder exists.
    if src is None or not _count(s, p, source_id, path, hidden):
        raise HTTPException(404, "Ordner nicht gefunden.")

    parts = path.split("/") if path else []
    levels = []
    for i in range(len(parts) + 1):
        at = "/".join(parts[:i])
        levels.append({"path": at, "folders": proj.folder_options(s, p, source_id, at, hidden)})

    files_q = (proj.visible_docs(p, source_id, path, hidden)
               .where(Document.rel_path.not_like(proj.like_under(path) + "/%", escape="\\") if path
                      else Document.rel_path.not_like("%/%"))
               .order_by(Document.name).limit(MAX_FILES))
    files = list(s.scalars(files_q))

    project = None
    for pr, prefix in s.execute(select(Project, ProjectFolder.path_prefix).join(
            ProjectFolder, ProjectFolder.project_id == Project.id).where(ProjectFolder.source_id == source_id)):
        if path and under(path, prefix) and proj.get_visible(s, p, pr.id):
            project = {"id": str(pr.id), "number": pr.number, "name": pr.name}
            break

    return {
        "source": {"id": str(src.id), "name": src.name},
        "path": path,
        "levels": levels,
        "project": project,
        "files": [{
            "id": str(d.id), "name": d.name, "title": d.title, "ext": d.ext, "size": d.size,
            "modified": d.mtime.isoformat(), "pages": d.page_count, "ocr": d.ocr_used, "open_url": d.open_url,
            "text_searched": d.status == "indexed", "text_note": _note(d),
        } for d in files],
        "more_files": len(files) == MAX_FILES,
    }
