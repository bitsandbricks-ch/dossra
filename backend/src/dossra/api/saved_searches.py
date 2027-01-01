"""Saved searches: list, save, change, delete and run. Rules: modules/saved_searches.py."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.auth import Principal
from ..core.models import Project, SavedSearch, User
from ..modules import projects as proj
from ..modules import saved_searches as saved
from ..modules import start
from . import search as search_api
from .deps import DB, principal

router = APIRouter(prefix="/api/saved-searches", tags=["saved searches"])

SCOPE_PATTERN = "^(privat|gruppe|projekt|buero)$"


class SavedIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    query: str = Field("", max_length=500)
    types: list[str] = []
    project_id: uuid.UUID | None = None
    scope: str = Field("privat", pattern=SCOPE_PATTERN)
    group_name: str | None = Field(None, max_length=200)


class SavedPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    query: str | None = Field(None, max_length=500)
    types: list[str] | None = None
    project_id: uuid.UUID | None = None
    scope: str | None = Field(None, pattern=SCOPE_PATTERN)
    group_name: str | None = Field(None, max_length=200)


def _clean_types(types: list[str]) -> list[str]:
    return sorted({t.strip().lower().lstrip(".") for t in types if t.strip()})


def _check_scope(s: Session, p: Principal, scope: str, group_name: str | None, project_id: uuid.UUID | None) -> None:
    if scope == "gruppe" and not group_name:
        raise HTTPException(422, "Für eine Team-Suche braucht es eine Gruppe.")
    if scope == "projekt" and project_id is None:
        raise HTTPException(422, "Für eine Projekt-Suche braucht es ein Projekt.")
    if project_id is not None and proj.get_visible(s, p, project_id) is None:
        raise HTTPException(404, "Projekt nicht gefunden.")
    if not saved.may_save_to(s, p, scope, group_name, project_id):
        raise HTTPException(403, "Hier darfst du keine Suche speichern.")


def _out(s: Session, p: Principal, x: SavedSearch, projects: dict[uuid.UUID, Project], owners: dict[uuid.UUID, str]) -> dict:
    pr = projects.get(x.project_id) if x.project_id else None
    return {"id": str(x.id), "name": x.name, "query": x.query, "types": x.types, "scope": x.scope,
            "group_name": x.group_name,
            "project": {"id": str(pr.id), "number": pr.number, "name": pr.name} if pr else None,
            "owner": owners.get(x.owner_id) if x.owner_id else None, "mine": x.owner_id == p.id,
            "can_edit": saved.may_change(s, p, x), "created": x.created_at.isoformat(), "updated": x.updated_at.isoformat()}


def _outs(s: Session, p: Principal, rows: list[SavedSearch]) -> list[dict]:
    pids = {x.project_id for x in rows if x.project_id}
    uids = {x.owner_id for x in rows if x.owner_id}
    projects = {x.id: x for x in s.scalars(select(Project).where(Project.id.in_(pids)))} if pids else {}
    owners = {uid: name for uid, name in s.execute(select(User.id, User.name).where(User.id.in_(uids)))} if uids else {}
    return [_out(s, p, x, projects, owners) for x in rows]


def _get(s: Session, p: Principal, sid: uuid.UUID) -> SavedSearch:
    x = saved.get_visible(s, p, sid)
    if x is None:  # not visible -> 404, never 403
        raise HTTPException(404, "Gespeicherte Suche nicht gefunden.")
    return x


@router.get("")
def list_saved(scope: str | None = Query(None, pattern=SCOPE_PATTERN), projekt: uuid.UUID | None = None,
               s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Saved searches this person may see. `projekt` lists those that belong to or filter on one project."""
    q = saved.visible_query(p)
    if scope:
        q = q.where(SavedSearch.scope == scope)
    if projekt:
        q = q.where(SavedSearch.project_id == projekt)
    return _outs(s, p, list(s.scalars(q.order_by(SavedSearch.name))))


@router.get("/options")
def options(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Where this person may save a search: office (admins), their NAS groups, projects they work on."""
    return saved.save_options(s, p)


@router.post("", status_code=201)
def create_saved(body: SavedIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    group = body.group_name if body.scope == "gruppe" else None
    _check_scope(s, p, body.scope, group, body.project_id)
    x = SavedSearch(name=body.name.strip(), query=body.query.strip(), types=_clean_types(body.types),
                    project_id=body.project_id, scope=body.scope, group_name=group, owner_id=p.id)
    s.add(x)
    s.flush()
    s.refresh(x)
    start.mark_seen(s, p, x.id, datetime.now(UTC))
    if x.scope != "privat":
        audit.record(s, p.id, "saved_search.create", str(x.id), scope=x.scope, name=x.name)
    return _outs(s, p, [x])[0]


@router.get("/{sid}")
def get_saved(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return _outs(s, p, [_get(s, p, sid)])[0]


@router.patch("/{sid}")
def patch_saved(sid: uuid.UUID, body: SavedPatch, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _get(s, p, sid)
    if not saved.may_change(s, p, x):
        raise HTTPException(403, "Diese Suche darfst du nicht ändern.")
    changes = body.model_dump(exclude_unset=True)
    scope = changes.get("scope", x.scope)
    project_id = changes["project_id"] if "project_id" in changes else x.project_id
    group = (changes.get("group_name") or x.group_name) if scope == "gruppe" else None
    if (scope, group, project_id) != (x.scope, x.group_name, x.project_id):
        _check_scope(s, p, scope, group, project_id)
    if "name" in changes and changes["name"] is not None:
        x.name = changes["name"].strip()
    if "query" in changes and changes["query"] is not None:
        x.query = changes["query"].strip()
    if "types" in changes and changes["types"] is not None:
        x.types = _clean_types(changes["types"])
    x.scope, x.group_name, x.project_id = scope, group, project_id
    s.flush()
    s.refresh(x)
    if x.scope != "privat" or "scope" in changes:
        audit.record(s, p.id, "saved_search.update", str(x.id), scope=x.scope, name=x.name)
    return _outs(s, p, [x])[0]


@router.delete("/{sid}", status_code=204)
def delete_saved(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    x = _get(s, p, sid)
    if not saved.may_change(s, p, x):
        raise HTTPException(403, "Diese Suche darfst du nicht löschen.")
    if x.scope != "privat":
        audit.record(s, p.id, "saved_search.delete", str(x.id), scope=x.scope, name=x.name)
    s.delete(x)


@router.post("/{sid}/seen", status_code=204)
def seen(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    """The person opened this search (Start page, Gespeichert): its "neu" count on the Start page starts again."""
    start.mark_seen(s, p, _get(s, p, sid).id, datetime.now(UTC))


@router.get("/{sid}/results")
def run_saved(sid: uuid.UUID, offset: int = Query(0, ge=0, le=10_000), limit: int = Query(20, ge=1, le=100),
              s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Run a saved search as the person asking: the same answer as /api/search, filtered by their own NAS groups."""
    x = _get(s, p, sid)
    if offset == 0:
        start.mark_seen(s, p, x.id, datetime.now(UTC))  # Start page: "neu" counts from now
    result = search_api.search(q=x.query, projekt=[x.project_id] if x.project_id else None,
                               typ=saved.extensions_for(x.types) or None, quelle=None, jahr=None,
                               tag=None, ordner=None, unterordner=True,
                               offset=offset, limit=limit, sort="relevanz", ausschluss="an", s=s, p=p)
    return {**result, "saved": _outs(s, p, [x])[0]}
