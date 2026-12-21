"""Projects: who may see and change them. Files stay governed by the NAS groups; a project only narrows a search and
adds context. Project roles: Leitung (change the project), Mitarbeit and Lesen (see it, search in it)."""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Project, ProjectMember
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
