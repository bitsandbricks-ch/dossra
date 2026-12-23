"""Projects: who may see and change them. Files stay governed by the NAS groups; a project only narrows a search and
adds context. Project roles: Leitung (change the project), Mitarbeit and Lesen (see it, search in it)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.access import EVERYONE, norm_prefix
from ..core.auth import Principal
from ..core.models import Document, Project, ProjectFolder, ProjectMember, Source
from ..search.index import fold


def visible_query(p: Principal):
    q = select(Project)
    if not p.is_admin:
        member = select(ProjectMember.project_id).where(ProjectMember.user_id == p.id)
        q = q.where(or_(Project.visibility == "buero", Project.id.in_(member)))
    return q


def get_visible(s: Session, p: Principal, project_id: uuid.UUID) -> Project | None:
    return s.scalar(visible_query(p).where(Project.id == project_id))


def role_in(s: Session, p: Principal, project_id: uuid.UUID) -> str | None:
    return s.scalar(select(ProjectMember.role).where(ProjectMember.project_id == project_id,
                                                     ProjectMember.user_id == p.id))


def can_edit(s: Session, p: Principal, project_id: uuid.UUID) -> bool:
    return p.is_admin or role_in(s, p, project_id) == "leitung"


def hidden_numbers(s: Session, p: Principal) -> list[str]:
    """Numbers of member-only projects this person is not in: their files are left out of searches."""
    if p.is_admin:
        return []
    member = select(ProjectMember.project_id).where(ProjectMember.user_id == p.id)
    rows = s.scalars(select(Project.number).where(Project.visibility == "mitglieder", Project.id.not_in(member)))
    return [n.lower() for n in rows]


def resolve_numbers(s: Session, p: Principal, text_: str) -> list[str]:
    """``projekt:2104`` or ``projekt:Musterhaus``: matching numbers among the projects this person may see."""
    t = fold(text_.strip()).lower()
    out = []
    for proj in s.scalars(visible_query(p)):
        number, name = fold(proj.number).lower(), fold(proj.name).lower()
        if number.startswith(t) or t in name:  # Schoental finds Schöntal (#24)
            out.append(proj.number.lower())
    return out


# --- linked folders: only what the person's NAS groups let them see -------------------------------------------------

def like_under(prefix: str) -> str:
    """LIKE pattern for everything below a folder. Escapes % and _ (folders like ``_Office`` are common)."""
    esc = norm_prefix(prefix).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return esc + "/%"


def visible_docs(p: Principal, source_id: uuid.UUID, prefix: str, exclude: list[str] | None = None):
    """Documents of one source below ``prefix`` that this person may see. Admins do not bypass the NAS groups.
    ``exclude``: folders to leave out (those of member-only projects the person is not in, see hidden_folders)."""
    pre = norm_prefix(prefix)
    q = select(Document).where(Document.source_id == source_id, Document.groups.overlap(list(p.nas_groups) + [EVERYONE]))
    if pre:
        q = q.where(or_(Document.rel_path.like(like_under(pre), escape="\\"), Document.rel_path == pre))
    for folder in exclude or []:
        q = q.where(Document.rel_path.not_like(like_under(folder), escape="\\"))
    return q


def hidden_folders(s: Session, p: Principal, source_id: uuid.UUID) -> list[str]:
    """Folders of one source linked to member-only projects this person is not in: like in a search, their files
    stay out of the folder browser."""
    numbers = hidden_numbers(s, p)
    if not numbers:
        return []
    rows = s.scalars(select(ProjectFolder.path_prefix).join(Project, Project.id == ProjectFolder.project_id).where(
        ProjectFolder.source_id == source_id, func.lower(Project.number).in_(numbers)))
    return [norm_prefix(x) for x in rows]


def names_by_folder(s: Session, p: Principal) -> list[tuple[uuid.UUID, str, Project]]:
    """(source, folder, project) of the projects this person may see, the deepest folder first."""
    rows = s.execute(visible_query(p).join(ProjectFolder, ProjectFolder.project_id == Project.id)
                     .add_columns(ProjectFolder.source_id, ProjectFolder.path_prefix)).all()
    return sorted(((sid, norm_prefix(prefix), pr) for pr, sid, prefix in rows), key=lambda x: -len(x[1]))


def visible_file_count(s: Session, p: Principal, source_id: uuid.UUID, prefix: str) -> int:
    sub = visible_docs(p, source_id, prefix).subquery()
    return s.scalar(select(func.count()).select_from(sub)) or 0


def folder_options(s: Session, p: Principal, source_id: uuid.UUID, prefix: str,
                   exclude: list[str] | None = None) -> list[dict]:
    """Subfolders directly below ``prefix`` that hold at least one file this person may see, with a file count.
    Built from the index, not from the NAS, so a folder the person cannot see never shows up."""
    pre = norm_prefix(prefix)
    sub = visible_docs(p, source_id, pre, exclude).subquery()
    rest = func.substr(sub.c.rel_path, len(pre) + 2) if pre else sub.c.rel_path
    child = func.split_part(rest, "/", 1).label("child")
    rows = s.execute(select(child, func.count()).where(rest.like("%/%")).group_by(child).order_by(child)).all()
    return [{"name": name, "path": f"{pre}/{name}" if pre else name, "files": n} for name, n in rows if name]


def visible_sources(s: Session, p: Principal) -> list[Source]:
    """Sources with at least one file this person may see."""
    has = select(Document.source_id).where(Document.groups.overlap(list(p.nas_groups) + [EVERYONE])).distinct()
    return list(s.scalars(select(Source).where(Source.id.in_(has)).order_by(Source.name)))
