"""Projects: list, detail, create and change, linked folders, members and norms."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import audit, module_registry
from ..core.access import norm_prefix
from ..core.auth import Principal
from ..core.models import Alert, Norm, Project, ProjectFolder, ProjectMember, ProjectNorm, Source, User
from ..modules import project_types
from ..modules import projects as proj
from ..modules.indexing import request_refresh
from ..modules.norms import replacement_alerts
from .deps import DB, admin, principal

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectIn(BaseModel):
    number: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=300)
    type: str | None = None  # None = the default type of the office's preset
    phase: str | None = None
    status: str = Field("aktiv", pattern="^(aktiv|abgeschlossen|archiviert)$")
    address: str | None = None
    municipality: str | None = None
    canton: str | None = Field(None, max_length=2)
    egrid: str | None = None
    tags: list[str] = []
    visibility: str = Field("buero", pattern="^(buero|mitglieder)$")
    description: str | None = None


class ProjectPatch(BaseModel):
    name: str | None = None
    type: str | None = None
    phase: str | None = None
    status: str | None = Field(None, pattern="^(aktiv|abgeschlossen|archiviert)$")
    address: str | None = None
    municipality: str | None = None
    canton: str | None = None
    egrid: str | None = None
    tags: list[str] | None = None
    visibility: str | None = Field(None, pattern="^(buero|mitglieder)$")
    description: str | None = None


class FolderIn(BaseModel):
    source_id: uuid.UUID
    path_prefix: str


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: str = Field("mitarbeit", pattern="^(leitung|mitarbeit|lesen)$")


class NormLink(BaseModel):
    norm_id: uuid.UUID
    note: str | None = None


def _summary(x: Project) -> dict:
    return {"id": str(x.id), "number": x.number, "name": x.name, "type": x.type,
            "type_label": project_types.label(x.type), "phase": x.phase, "status": x.status,
            "municipality": x.municipality, "canton": x.canton, "tags": x.tags, "visibility": x.visibility}


def _get(s: Session, p: Principal, pid: uuid.UUID) -> Project:
    x = proj.get_visible(s, p, pid)
    if x is None:
        raise HTTPException(404, "Projekt nicht gefunden.")
    return x


def _editable(s: Session, p: Principal, pid: uuid.UUID) -> Project:
    x = _get(s, p, pid)
    if not proj.can_edit(s, p, pid):
        raise HTTPException(403, "Nur die Projektleitung oder Administratoren können das ändern.")
    return x


def _check_type(s: Session, type_id: str) -> None:
    """A new type must be known and its module must allow new work (active, trial, grace)."""
    t = project_types.BY_ID.get(type_id)
    if t is None:
        raise HTTPException(422, f"Unbekannter Projekttyp: {type_id}")
    if not project_types.selectable(s, type_id):
        name = module_registry.BY_ID[t.module].name if t.module else t.label
        raise HTTPException(402, f"Der Projekttyp {t.label} braucht {name}. Das ist nicht lizenziert oder "
                                 "abgelaufen (System › Module und Lizenz).")


@router.get("/types")
def list_types(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Project types with their licence state, and the default for a new project (Idee 22)."""
    return project_types.options(s)


@router.get("")
def list_projects(status: str | None = None, q: str | None = None, typ: str | None = None, s: Session = DB,
                  p: Principal = Depends(principal)) -> list[dict]:
    query = proj.visible_query(p)
    if status:
        query = query.where(Project.status == status)
    if typ:
        query = query.where(Project.type.in_([t for t in typ.split(",") if t]))
    if q:
        like = f"%{q.lower()}%"
        query = query.where(func.lower(Project.number + " " + Project.name + " " + func.coalesce(Project.municipality, ""))
                            .like(like))
    return [_summary(x) for x in s.scalars(query.order_by(Project.number.desc()))]


@router.post("", status_code=201)
def create_project(body: ProjectIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    data = body.model_dump()
    data["type"] = data["type"] or project_types.options(s)["default"]
    _check_type(s, data["type"])
    x = Project(**data)
    s.add(x)
    try:
        s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, f"Projektnummer {body.number} gibt es schon.") from exc
    audit.record(s, p.id, "project.create", str(x.id), number=x.number)
    return _summary(x)


@router.get("/{pid}")
def get_project(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _get(s, p, pid)
    sources = {r.id: r.name for r in s.scalars(select(Source))}
    # Only folders with at least one file this person may see. The path of any other folder stays hidden: the NAS
    # decides, and a project must not reveal folder names the NAS hides (admins included).
    folders, hidden = [], 0
    for f in s.scalars(select(ProjectFolder).where(ProjectFolder.project_id == x.id).order_by(ProjectFolder.path_prefix)):
        n = proj.visible_file_count(s, p, f.source_id, f.path_prefix)
        if n == 0:
            hidden += 1
            continue
        folders.append({"id": str(f.id), "source_id": str(f.source_id), "source": sources.get(f.source_id),
                        "path": f.path_prefix, "files": n})
    members = [{"user_id": str(u.id), "name": u.name, "email": u.email, "role": m.role}
               for m, u in s.execute(select(ProjectMember, User).join(User, User.id == ProjectMember.user_id)
                                     .where(ProjectMember.project_id == x.id).order_by(User.name))]
    norms = [{"id": str(n.id), "code": n.code, "edition": n.edition, "title": n.title, "status": n.status,
              "note": pn.note}
             for pn, n in s.execute(select(ProjectNorm, Norm).join(Norm, Norm.id == ProjectNorm.norm_id)
                                    .where(ProjectNorm.project_id == x.id).order_by(Norm.code))]
    alerts = [{"id": str(a.id), "title": a.title, "body": a.body, "created": a.created_at.isoformat()}
              for a in s.scalars(select(Alert).where(Alert.project_id == x.id, Alert.resolved_at.is_(None)))]
    return {**_summary(x), "address": x.address, "egrid": x.egrid, "description": x.description,
            "folders": folders, "hidden_folders": hidden, "members": members, "norms": norms, "alerts": alerts,
            "my_role": proj.role_in(s, p, x.id), "can_edit": proj.can_edit(s, p, x.id),
            "type_info": project_types.info(s, x.type)}


@router.patch("/{pid}")
def patch_project(pid: uuid.UUID, body: ProjectPatch, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    x = _editable(s, p, pid)
    changes = body.model_dump(exclude_unset=True)
    if "visibility" in changes and not p.is_admin:
        raise HTTPException(403, "Nur Administratoren ändern die Sichtbarkeit.")
    if changes.get("type") is None:
        changes.pop("type", None)
    elif changes["type"] != x.type:
        # Changing the type only hides tabs; their data stays and comes back with the type.
        _check_type(s, changes["type"])
    for k, v in changes.items():
        setattr(x, k, v)
    audit.record(s, p.id, "project.update", str(x.id), fields=",".join(changes))
    return _summary(x)


@router.delete("/{pid}", status_code=204)
def delete_project(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> None:
    x = _get(s, p, pid)
    s.delete(x)
    audit.record(s, p.id, "project.delete", str(pid), number=x.number)
    request_refresh(s, actor_id=str(p.id))


@router.post("/{pid}/folders", status_code=201)
def add_folder(pid: uuid.UUID, body: FolderIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    _editable(s, p, pid)
    # Only folders the person can see on the NAS can be linked, so nobody can probe for hidden folder names.
    if s.get(Source, body.source_id) is None or proj.visible_file_count(s, p, body.source_id, body.path_prefix) == 0:
        raise HTTPException(404, "Ordner nicht gefunden.")
    f = ProjectFolder(project_id=pid, source_id=body.source_id, path_prefix=norm_prefix(body.path_prefix))
    s.add(f)
    try:
        s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Dieser Ordner ist schon verknüpft.") from exc
    request_refresh(s, body.source_id, actor_id=str(p.id))
    audit.record(s, p.id, "project.folder.add", str(pid), path=f.path_prefix)
    return {"id": str(f.id), "path": f.path_prefix}


@router.delete("/{pid}/folders/{fid}", status_code=204)
def remove_folder(pid: uuid.UUID, fid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    _editable(s, p, pid)
    f = s.get(ProjectFolder, fid)
    if f is None or f.project_id != pid:
        raise HTTPException(404, "Ordner nicht gefunden.")
    s.delete(f)
    request_refresh(s, f.source_id, actor_id=str(p.id))


@router.get("/{pid}/folder-options")
def folder_options(pid: uuid.UUID, source_id: uuid.UUID | None = None, path: str = "", s: Session = DB,
                   p: Principal = Depends(principal)) -> dict:
    """Folder picker for linking: the sources, then the subfolders of ``path``. Only folders with files this person
    may see, taken from the index."""
    _editable(s, p, pid)
    sources = [{"id": str(x.id), "name": x.name} for x in proj.visible_sources(s, p)]
    if source_id is None:
        return {"sources": sources, "path": "", "folders": [], "files": 0}
    if str(source_id) not in {x["id"] for x in sources}:
        raise HTTPException(404, "Quelle nicht gefunden.")
    pre = norm_prefix(path)
    files = proj.visible_file_count(s, p, source_id, pre)
    if pre and files == 0:
        raise HTTPException(404, "Ordner nicht gefunden.")
    return {"sources": sources, "path": pre, "folders": proj.folder_options(s, p, source_id, pre), "files": files}


@router.get("/{pid}/people")
def people(pid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """People who can be added as members (for the project lead, who cannot open the admin user list)."""
    _editable(s, p, pid)
    return [{"id": str(u.id), "name": u.name, "email": u.email}
            for u in s.scalars(select(User).where(User.active.is_(True)).order_by(User.name))]


@router.put("/{pid}/members")
def set_member(pid: uuid.UUID, body: MemberIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    _editable(s, p, pid)
    if s.get(User, body.user_id) is None:
        raise HTTPException(404, "Person nicht gefunden.")
    m = s.get(ProjectMember, (pid, body.user_id))
    if m is None:
        s.add(ProjectMember(project_id=pid, user_id=body.user_id, role=body.role))
    else:
        m.role = body.role
    audit.record(s, p.id, "project.member.set", str(pid), user=body.user_id, role=body.role)
    return {"ok": True}


@router.delete("/{pid}/members/{uid}", status_code=204)
def remove_member(pid: uuid.UUID, uid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    _editable(s, p, pid)
    s.execute(delete(ProjectMember).where(ProjectMember.project_id == pid, ProjectMember.user_id == uid))


@router.put("/{pid}/norms")
def link_norm(pid: uuid.UUID, body: NormLink, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    _editable(s, p, pid)
    if s.get(Norm, body.norm_id) is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    link = s.get(ProjectNorm, (pid, body.norm_id))
    if link is None:
        s.add(ProjectNorm(project_id=pid, norm_id=body.norm_id, note=body.note))
    else:
        link.note = body.note
    s.flush()
    replacement_alerts(s)
    return {"ok": True}


@router.delete("/{pid}/norms/{nid}", status_code=204)
def unlink_norm(pid: uuid.UUID, nid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    _editable(s, p, pid)
    s.execute(delete(ProjectNorm).where(ProjectNorm.project_id == pid, ProjectNorm.norm_id == nid))
