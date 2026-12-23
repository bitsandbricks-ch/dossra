"""Norm register, change alerts and watched pages: number, edition, status, the office's own notes and a link to the
publisher. An entry's full text is kept only when "Volltext im Index" is switched on for it (docs/grundlagen.md)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import audit, jobs
from ..core.auth import Principal
from ..core.models import NORM_PACKS, NORM_STATUSES, Alert, Norm, Project, ProjectNorm, Watch
from ..modules import grundlagen as gl
from ..modules import norms as nm
from ..modules import projects as proj
from ..modules import watch_sources as ws
from .deps import DB, admin, principal

router = APIRouter(prefix="/api", tags=["norms"])

STATUS_RE = "^(" + "|".join(NORM_STATUSES) + ")$"
PACK_RE = "^(" + "|".join(NORM_PACKS) + ")$"


class Section(BaseModel):
    ziffer: str = Field(max_length=40)
    titel: str = Field("", max_length=200)
    notiz: str = Field("", max_length=2000, description="The office's own words, never quoted norm text")


class NormIn(BaseModel):
    code: str = Field(min_length=2, max_length=60)
    edition: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=500)
    publisher: str = "SIA"
    status: str = Field("gültig", pattern=STATUS_RE)
    valid_from: date | None = None
    topics: list[str] = []
    keywords: list[str] = []
    sections: list[Section] = []
    viewer_url: HttpUrl | None = None
    office_note: str | None = None
    verified: bool = False
    pack: str | None = Field(None, pattern=PACK_RE, description="Empty: chosen from the number (modules/grundlagen.py)")
    full_text_url: HttpUrl | None = None
    file_path: str | None = Field(None, max_length=1000)
    deadline: date | None = None
    text_indexed: bool = False
    licence_note: str | None = Field(None, max_length=2000)


class NormPatch(BaseModel):
    title: str | None = None
    status: str | None = Field(None, pattern=STATUS_RE)
    valid_from: date | None = None
    topics: list[str] | None = None
    keywords: list[str] | None = None
    sections: list[Section] | None = None
    viewer_url: HttpUrl | None = None
    office_note: str | None = None
    verified: bool | None = None
    pack: str | None = Field(None, pattern=PACK_RE)
    full_text_url: HttpUrl | None = None
    file_path: str | None = Field(None, max_length=1000)
    deadline: date | None = None
    text_indexed: bool | None = Field(None, description="Volltext im Index; off keeps the link, deletes the text")
    licence_note: str | None = Field(None, max_length=2000)


class NewEdition(BaseModel):
    edition: str = Field(min_length=2, max_length=40)
    valid_from: date | None = None
    title: str | None = None


class WatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    norm_id: uuid.UUID | None = None


class WatchPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    url: HttpUrl | None = None
    norm_id: uuid.UUID | None = None
    enabled: bool | None = None


def _card(n: Norm, extra: dict[str, Any] | None = None) -> dict:
    return {"pack": n.pack, "text": gl.text_mode(n), "full_text_url": n.full_text_url, "file_path": n.file_path,
            "deadline": n.deadline.isoformat() if n.deadline else None, "paid": gl.is_paid(n.code, n.publisher),
            "text_indexed": n.text_indexed, "licence_note": n.licence_note, "text_status": n.text_status,
            "text_error": n.text_error, "text_pages": n.text_pages,
            "text_loaded_at": n.text_loaded_at.isoformat() if n.text_loaded_at else None, "upload_name": n.upload_name,
            "id": str(n.id), "code": n.code, "edition": n.edition, "title": n.title, "publisher": n.publisher,
            "status": n.status, "valid_from": n.valid_from.isoformat() if n.valid_from else None,
            "replaced_by_id": str(n.replaced_by_id) if n.replaced_by_id else None, "topics": n.topics,
            "keywords": n.keywords, "sections": n.sections, "viewer_url": n.viewer_url, "office_note": n.office_note,
            "verified": n.verified, "updated": n.updated_at.isoformat() if n.updated_at else None, **(extra or {})}


def _dump(body: BaseModel, **kw) -> dict:
    d = body.model_dump(**kw)
    for k in ("viewer_url", "full_text_url"):
        if d.get(k) is not None:
            d[k] = str(d[k])
    return d


def _refuse_full_text(s: Session, code: str, publisher: str | None, full_text_url: str | None, file_path: str | None,
                      text_indexed: bool, uploaded: bool = False) -> None:
    err = gl.check_full_text(code, publisher, full_text_url, file_path, text_indexed,
                             gl.get_settings(s)["paid_full_text"], uploaded=uploaded)
    if err:
        raise HTTPException(422, err)


def _text_switched(s: Session, n: Norm, was_on: bool, source_changed: bool) -> None:
    """Load the text when the switch goes on (or its source changes); drop it, keeping the link, when it goes off."""
    if n.text_indexed and (not was_on or source_changed or n.text_status != "geladen"):
        gl.request_text(s, n)
    elif was_on and not n.text_indexed:
        gl.drop_text(s, n)


@router.get("/norms")
def list_norms(q: str | None = None, status: str | None = None, publisher: str | None = None, s: Session = DB,
               p: Principal = Depends(principal)) -> list[dict]:
    query = select(Norm)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(or_(func.lower(Norm.code).like(like), func.lower(Norm.title).like(like),
                                func.lower(func.array_to_string(Norm.keywords, " ")).like(like)))
    if status:
        query = query.where(Norm.status == status)
    if publisher:
        query = query.where(Norm.publisher == publisher)
    usage = dict(s.execute(select(ProjectNorm.norm_id, func.count()).group_by(ProjectNorm.norm_id)).all())
    return [_card(n, {"projects": usage.get(n.id, 0)}) for n in s.scalars(query.order_by(Norm.code, Norm.edition.desc()))]


@router.get("/norms/{nid}")
def get_norm(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    visible = {x.id for x in s.scalars(proj.visible_query(p))}
    projects = [{"id": str(x.id), "number": x.number, "name": x.name, "status": x.status}
                for x in s.scalars(select(Project).join(ProjectNorm, ProjectNorm.project_id == Project.id)
                                   .where(ProjectNorm.norm_id == n.id)) if x.id in visible]
    editions = [{"id": str(x.id), "edition": x.edition, "status": x.status}
                for x in s.scalars(select(Norm).where(Norm.code == n.code).order_by(Norm.edition.desc()))]
    return _card(n, {"projects": projects, "editions": editions})


@router.post("/norms", status_code=201)
def create_norm(body: NormIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    data = _dump(body)
    data["pack"] = data.get("pack") or gl.default_pack(body.code, body.publisher)
    _refuse_full_text(s, body.code, body.publisher, data.get("full_text_url"), data.get("file_path"),
                      body.text_indexed)
    n = Norm(**data)
    s.add(n)
    try:
        s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, f"{body.code}:{body.edition} ist schon im Register.") from exc
    _text_switched(s, n, was_on=False, source_changed=False)
    jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    audit.record(s, p.id, "norm.create", str(n.id), code=n.code, edition=n.edition)
    return _card(n)


@router.patch("/norms/{nid}")
def patch_norm(nid: uuid.UUID, body: NormPatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    changes = _dump(body, exclude_unset=True)
    if changes.get("pack", "") is None:
        changes.pop("pack")  # NOT NULL: leaving it empty keeps the pack
    if changes.get("text_indexed", "") is None:
        changes.pop("text_indexed")
    _refuse_full_text(s, n.code, n.publisher, changes.get("full_text_url", n.full_text_url),
                      changes.get("file_path", n.file_path), changes.get("text_indexed", n.text_indexed),
                      uploaded=bool(n.upload_name))
    was_on = n.text_indexed
    source_changed = any(k in changes and changes[k] != getattr(n, k) for k in ("full_text_url", "file_path"))
    for k, v in changes.items():
        setattr(n, k, v)
    s.flush()
    _text_switched(s, n, was_on, source_changed)
    if "status" in changes:
        nm.replacement_alerts(s)
    jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    audit.record(s, p.id, "norm.update", str(n.id), fields=",".join(changes))
    return _card(n)


@router.post("/norms/{nid}/new-edition", status_code=201)
def new_edition(nid: uuid.UUID, body: NewEdition, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    old = s.get(Norm, nid)
    if old is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    if s.scalar(select(Norm).where(Norm.code == old.code, Norm.edition == body.edition)):
        raise HTTPException(409, f"{old.code}:{body.edition} ist schon im Register.")
    new = nm.replace_edition(s, old, edition=body.edition, valid_from=body.valid_from, title=body.title)
    audit.record(s, p.id, "norm.new_edition", str(new.id), code=new.code, edition=new.edition, old=old.edition)
    return _card(new)


@router.delete("/norms/{nid}", status_code=204)
def delete_norm(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> None:
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    s.delete(n)
    gl.upload_path(nid).unlink(missing_ok=True)
    jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    audit.record(s, p.id, "norm.delete", str(nid), code=n.code, edition=n.edition)


# --- the office's own copy, uploaded (docs/grundlagen.md) ------------------------------------------------------------

@router.post("/norms/{nid}/datei")
async def upload_copy(nid: uuid.UUID, file: UploadFile, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Upload the office's own PDF of this entry. It stays in the data folder and its text goes into the index
    ("Volltext im Index" goes on); "Nur Link" takes the text out again and keeps the file."""
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    data = await file.read(gl.MAX_UPLOAD + 1)
    try:
        gl.save_upload(s, n, data, file.filename or "Kopie.pdf")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit.record(s, p.id, "norm.upload", str(n.id), code=n.code, name=n.upload_name, size=len(data))
    return _card(n)


@router.get("/norms/{nid}/datei")
def download_copy(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> FileResponse:
    n = s.get(Norm, nid)
    if n is None or not gl.has_upload(n):
        raise HTTPException(404, "Keine hochgeladene Kopie.")
    return FileResponse(gl.upload_path(n.id), media_type="application/pdf", filename=n.upload_name,
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-store"})


@router.delete("/norms/{nid}/datei")
def delete_copy(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Norm nicht gefunden.")
    name = n.upload_name
    gl.remove_upload(s, n)
    audit.record(s, p.id, "norm.upload_delete", str(n.id), code=n.code, name=name)
    return _card(n)


@router.post("/norms/import")
async def import_norms(file: UploadFile, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    raw = await file.read(2_000_000)
    try:
        text_ = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_ = raw.decode("cp1252")
    n = nm.import_csv(s, text_)
    audit.record(s, p.id, "norm.import", None, rows=n)
    return {"imported": n}


# --- alerts -------------------------------------------------------------------------------------------------------

@router.get("/alerts")
def list_alerts(open_only: bool = True, kind: str | None = None, norm_id: uuid.UUID | None = None, s: Session = DB,
                p: Principal = Depends(principal)) -> list[dict]:
    visible = {x.id for x in s.scalars(proj.visible_query(p))}
    q = select(Alert).order_by(Alert.created_at.desc()).limit(200)
    if open_only:
        q = q.where(Alert.resolved_at.is_(None))
    if kind:
        q = q.where(Alert.kind == kind)
    if norm_id:
        q = q.where(Alert.norm_id == norm_id)
    return [{"id": str(a.id), "kind": a.kind, "title": a.title, "body": a.body, "created": a.created_at.isoformat(),
             "resolved": a.resolved_at.isoformat() if a.resolved_at else None,
             "norm_id": str(a.norm_id) if a.norm_id else None, "project_id": str(a.project_id) if a.project_id else None,
             "watch_id": str(a.watch_id) if a.watch_id else None}
            for a in s.scalars(q) if a.project_id is None or a.project_id in visible]


@router.post("/alerts/{aid}/resolve")
def resolve_alert(aid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    a = s.get(Alert, aid)
    if a is None or (a.project_id and proj.get_visible(s, p, a.project_id) is None):
        raise HTTPException(404, "Meldung nicht gefunden.")
    if a.project_id and not proj.can_edit(s, p, a.project_id):
        raise HTTPException(403, "Nur die Projektleitung oder Administratoren können das erledigen.")
    if a.project_id is None and not p.is_admin:
        raise HTTPException(403, "Nur Administratoren können das erledigen.")
    a.resolved_at, a.resolved_by = datetime.now(UTC), p.id
    return {"ok": True}


# --- watches ------------------------------------------------------------------------------------------------------

@router.get("/watches")
def list_watches(s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    return [{"id": str(w.id), "name": w.name, "url": w.url, "norm_id": str(w.norm_id) if w.norm_id else None,
             "enabled": w.enabled, "last_checked": w.last_checked_at.isoformat() if w.last_checked_at else None,
             "last_changed": w.last_changed_at.isoformat() if w.last_changed_at else None, "status": w.last_status,
             "source": w.source, "auto": w.auto, "version": w.last_version}
            for w in s.scalars(select(Watch).order_by(Watch.name))]


@router.post("/watches", status_code=201)
def add_watch(body: WatchIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    w = Watch(name=body.name, url=str(body.url), norm_id=body.norm_id, source=ws.detect_source(str(body.url)))
    s.add(w)
    s.flush()
    audit.record(s, p.id, "watch.create", str(w.id), url=w.url)
    return {"id": str(w.id)}


@router.patch("/watches/{wid}")
def patch_watch(wid: uuid.UUID, body: WatchPatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Rename, move to another URL, link to a norm, or pause. A new URL starts fresh (no old fingerprint)."""
    w = s.get(Watch, wid)
    if w is None:
        raise HTTPException(404, "Nicht gefunden.")
    changes = body.model_dump(exclude_unset=True)
    if "url" in changes and changes["url"] is not None:
        changes["url"] = str(changes["url"])
        if changes["url"] != w.url:
            w.last_hash = w.last_checked_at = w.last_changed_at = w.last_status = w.last_version = None
            w.source = ws.detect_source(changes["url"])
    for k, v in changes.items():
        if k in ("name", "url", "enabled") and v is None:
            continue
        setattr(w, k, v)
    audit.record(s, p.id, "watch.update", str(w.id), fields=",".join(changes))
    return {"ok": True}


@router.post("/watches/check", status_code=202)
def check_watches_now(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Queue a check of all watched pages now instead of waiting for the weekly run."""
    jobs.enqueue(s, kind="norms.check_watches", dedupe_key=jobs.ALL)
    audit.record(s, p.id, "watch.check", None)
    return {"queued": True}


@router.delete("/watches/{wid}", status_code=204)
def delete_watch(wid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> None:
    w = s.get(Watch, wid)
    if w is None:
        raise HTTPException(404, "Nicht gefunden.")
    s.delete(w)
