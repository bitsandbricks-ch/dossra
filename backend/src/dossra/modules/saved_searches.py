"""Saved searches: who may see, save and change them.

A saved search stores a query and its filters, never results. Whoever opens one runs the search with their own NAS
groups, so a shared search never shows anyone a file the NAS hides from them.

| Scope     | Who sees it                         | Who may save there                 | Who may change or delete it          |
| --------- | ----------------------------------- | ---------------------------------- | ------------------------------------ |
| `privat`  | the owner                           | everyone                           | the owner                            |
| `gruppe`  | members of the NAS group (a team)   | members of that group              | the owner, admins in the group       |
| `projekt` | everyone who may see the project    | admins, project Leitung, Mitarbeit | the owner, admins, project Leitung   |
| `buero`   | everyone                            | admins                             | the owner, admins                    |

Two more rules: a search filtered on a project is hidden from people who may not see that project (its name would
leak), and admins do not bypass NAS groups here either: an admin outside a group does not see the group's searches.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Project, SavedSearch
from . import projects as proj

# The search page's file type filters and their endings. Keep in step with web/src/pages/search/filters.ts.
TYPE_FILTERS = {
    "pdf": ["pdf"],
    "word": ["doc", "docx", "docm", "rtf", "odt"],
    "excel": ["xls", "xlsx", "xlsm", "csv", "ods"],
    "powerpoint": ["ppt", "pptx", "odp"],
    "ifc": ["ifc", "ifczip"],
    "bild": ["jpg", "jpeg", "png", "tif", "tiff", "heic"],
    "text": ["txt", "md"],
    "plan": ["dwg", "dxf"],
    "mail": ["msg", "eml"],
    "video": ["mp4", "m4v", "mov", "mkv", "avi"],
}


def extensions_for(types: list[str]) -> list[str]:
    """Filter keys ("word") -> file endings for /api/search. Any other value is a file ending (".skp")."""
    return [e for t in types for e in TYPE_FILTERS.get(t, [t.lstrip(".")])]


def _visible_projects(p: Principal):
    return proj.visible_query(p).with_only_columns(Project.id)


def visible_query(p: Principal):
    """Saved searches this person may see, newest first within each scope."""
    visible_projects = _visible_projects(p)
    return (select(SavedSearch)
            .where(or_(and_(SavedSearch.scope == "privat", SavedSearch.owner_id == p.id),
                       SavedSearch.scope == "buero",
                       and_(SavedSearch.scope == "gruppe", SavedSearch.group_name.in_(list(p.nas_groups))),
                       and_(SavedSearch.scope == "projekt", SavedSearch.project_id.in_(visible_projects))),
                   or_(SavedSearch.project_id.is_(None), SavedSearch.project_id.in_(visible_projects))))


def get_visible(s: Session, p: Principal, saved_id: uuid.UUID) -> SavedSearch | None:
    return s.scalar(visible_query(p).where(SavedSearch.id == saved_id))


def may_save_to(s: Session, p: Principal, scope: str, group_name: str | None, project_id: uuid.UUID | None) -> bool:
    """May this person save a search into this scope? The project filter must be visible in every scope."""
    if project_id is not None and proj.get_visible(s, p, project_id) is None:
        return False
    if scope == "privat":
        return True
    if scope == "gruppe":
        return group_name is not None and group_name in p.nas_groups
    if scope == "projekt":
        return project_id is not None and (p.is_admin or proj.role_in(s, p, project_id) in ("leitung", "mitarbeit"))
    if scope == "buero":
        return p.is_admin
    return False


def may_change(s: Session, p: Principal, x: SavedSearch) -> bool:
    """May this person change or delete a saved search they can see?"""
    if x.owner_id == p.id:
        return True
    if x.scope == "privat":
        return False
    if x.scope == "projekt":
        return p.is_admin or proj.role_in(s, p, x.project_id) == "leitung"
    return p.is_admin  # gruppe (admin is in the group, else it would not be visible) and buero


def save_options(s: Session, p: Principal) -> dict:
    """Where this person may save: for the scope picker in the UI."""
    projects = [x for x in s.scalars(proj.visible_query(p).where(Project.status == "aktiv")
                                     .order_by(Project.number.desc()))
                if may_save_to(s, p, "projekt", None, x.id)]
    return {"buero": p.is_admin, "groups": sorted(g for g in p.nas_groups if g != "*"),
            "projects": [{"id": str(x.id), "number": x.number, "name": x.name} for x in projects]}
