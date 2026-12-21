"""Administration: people, sources (connectors), folder rules, jobs, schedules and the index.

Sources are added here at runtime: pick a provider, fill in its settings and secrets, test, sync. Secrets are sealed
with AES-GCM (core/crypto.py) and never sent back to the browser.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core import audit, auth, jobs
from ..core.access import norm_prefix
from ..core.auth import Principal
from ..core.crypto import open_sealed, seal
from ..core.models import AccessRule, Document, Job, Schedule, Source, User, UserSession
from ..core.scheduler import ScheduleError, enqueue_now, first_run, validate_timing
from ..modules.indexing import request_refresh
from ..providers.runtime import instance, registry
from ..providers.sdk import ProviderContext
from .deps import DB, admin
from .licence import require_indexing

router = APIRouter(prefix="/api/admin", tags=["admin"])


# --- people -------------------------------------------------------------------------------------------------------

class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(min_length=1, max_length=200)
    role: str = Field("member", pattern="^(admin|member)$")
    nas_groups: list[str] = []
    password: str | None = None


class UserPatch(BaseModel):
    name: str | None = None
    role: str | None = Field(None, pattern="^(admin|member)$")
    nas_groups: list[str] | None = None
    active: bool | None = None
    password: str | None = None


def _user(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "name": u.name, "role": u.role, "nas_groups": u.nas_groups,
            "active": u.active, "last_login": u.last_login_at.isoformat() if u.last_login_at else None}


@router.get("/users")
def list_users(s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    return [_user(u) for u in s.scalars(select(User).order_by(User.name))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    try:
        pw = auth.hash_password(body.password) if body.password else None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    u = User(email=body.email.strip().lower(), name=body.name, role=body.role,
             nas_groups=sorted({g.strip() for g in body.nas_groups if g.strip()}), password_hash=pw)
    s.add(u)
    try:
        s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Diese E-Mail gibt es schon.") from exc
    audit.record(s, p.id, "user.create", str(u.id), email=u.email)
    return _user(u)


@router.patch("/users/{uid}")
def patch_user(uid: uuid.UUID, body: UserPatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    u = s.get(User, uid)
    if u is None:
        raise HTTPException(404, "Person nicht gefunden.")
    ch = body.model_dump(exclude_unset=True)
    if uid == p.id and (ch.get("role") == "member" or ch.get("active") is False):
        raise HTTPException(409, "Du kannst dir die Admin-Rechte nicht selbst entziehen.")
    if "password" in ch:
        try:
            u.password_hash = auth.hash_password(ch.pop("password"))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if "nas_groups" in ch:
        ch["nas_groups"] = sorted({g.strip() for g in ch["nas_groups"] if g.strip()})
    for k, v in ch.items():
        setattr(u, k, v)
    if ch.get("active") is False or "nas_groups" in ch or "role" in ch:
        s.execute(delete(UserSession).where(UserSession.user_id == u.id))  # rights changed: sign in again
    audit.record(s, p.id, "user.update", str(u.id), fields=",".join(body.model_dump(exclude_unset=True)))
    return _user(u)


@router.get("/groups")
def known_groups(s: Session = DB, p: Principal = Depends(admin)) -> list[str]:
    """Every group name in use, for the pickers."""
    names: set[str] = set()
    for arr in s.scalars(select(User.nas_groups)):
        names.update(arr)
    for arr in s.scalars(select(AccessRule.groups)):
        names.update(arr)
    for arr in s.scalars(select(Source.default_groups)):
        names.update(arr)
    return sorted(names)


# --- providers and sources ----------------------------------------------------------------------------------------

@router.get("/providers")
def list_providers(p: Principal = Depends(admin)) -> list[dict]:
    out = []
    for cls in registry().all():
        m = cls.manifest
        out.append({"id": m.id, "name": m.name, "description": m.description, "version": m.version,
                    "capabilities": m.capabilities, "secrets": [x.model_dump() for x in m.secrets],
                    "source_permissions": m.source_permissions, "settings_schema": cls.Settings.model_json_schema()})
    return out


class SourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    provider_id: str
    settings: dict[str, Any] = {}
    secrets: dict[str, str] = Field({}, description="Write-only. Empty values keep the stored secret.")
    default_groups: list[str] = []
    ocr_enabled: bool = True
    enabled: bool = True


class SourcePatch(BaseModel):
    name: str | None = None
    settings: dict[str, Any] | None = None
    secrets: dict[str, str] | None = None
    default_groups: list[str] | None = None
    ocr_enabled: bool | None = None
    enabled: bool | None = None


def _source(s: Session, x: Source) -> dict:
    counts = dict(s.execute(select(Document.status, func.count()).where(Document.source_id == x.id)
                            .group_by(Document.status)).all())
    try:
        m = registry().get(x.provider_id).manifest
        stored = set(open_sealed(x.secrets_enc, f"source:{x.id}"))
        secrets = [{"key": f.key, "label": f.label, "set": f.key in stored} for f in m.secrets]
        pname = m.name
    except Exception:  # noqa: BLE001 - an unknown provider or a lost key must not break the admin page
        secrets, pname = [], x.provider_id
    return {"id": str(x.id), "name": x.name, "provider_id": x.provider_id, "provider": pname, "settings": x.settings,
            "secrets": secrets, "default_groups": x.default_groups, "ocr_enabled": x.ocr_enabled, "enabled": x.enabled,
            "last_sync": x.last_sync_at.isoformat() if x.last_sync_at else None, "status": x.last_status,
            "files": sum(counts.values()), "indexed": counts.get("indexed", 0), "errors": counts.get("error", 0)}


def _validate(provider_id: str, settings: dict[str, Any], secrets: dict[str, str]) -> dict[str, Any]:
    try:
        cls = registry().get(provider_id)
    except LookupError as exc:
        raise HTTPException(422, f"Unbekannter Anschluss: {provider_id}") from exc
    try:
        clean = cls.Settings.model_validate(settings).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, f"Einstellungen ungültig: {exc.errors()[0]['loc']} {exc.errors()[0]['msg']}") from exc
    missing = [f.label for f in cls.manifest.secrets if f.required and not secrets.get(f.key)]
    if missing:
        raise HTTPException(422, "Fehlt: " + ", ".join(missing))
    return clean


def _groups(gs: list[str]) -> list[str]:
    return sorted({g.strip() for g in gs if g.strip()})


@router.get("/sources")
def list_sources(s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    return [_source(s, x) for x in s.scalars(select(Source).order_by(Source.name))]


@router.post("/sources", status_code=201)
def create_source(body: SourceIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    secrets = {k: v for k, v in body.secrets.items() if v}
    clean = _validate(body.provider_id, body.settings, secrets)
    x = Source(id=uuid.uuid4(), name=body.name, provider_id=body.provider_id, settings=clean,
               default_groups=_groups(body.default_groups), ocr_enabled=body.ocr_enabled, enabled=body.enabled)
    x.secrets_enc = seal(secrets, f"source:{x.id}") if secrets else None
    s.add(x)
    s.flush()
    audit.record(s, p.id, "source.create", str(x.id), provider=x.provider_id)  # never the secrets
    return _source(s, x)


@router.patch("/sources/{sid}")
def patch_source(sid: uuid.UUID, body: SourcePatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    x = s.get(Source, sid)
    if x is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    secrets = open_sealed(x.secrets_enc, f"source:{x.id}")
    if body.secrets:
        secrets.update({k: v for k, v in body.secrets.items() if v})
    settings = body.settings if body.settings is not None else x.settings
    x.settings = _validate(x.provider_id, settings, secrets)
    x.secrets_enc = seal(secrets, f"source:{x.id}") if secrets else None
    for k in ("name", "ocr_enabled", "enabled"):
        v = getattr(body, k)
        if v is not None:
            setattr(x, k, v)
    if body.default_groups is not None:
        x.default_groups = _groups(body.default_groups)
        request_refresh(s, x.id, actor_id=str(p.id))
    audit.record(s, p.id, "source.update", str(x.id), fields=",".join(body.model_dump(exclude_unset=True)))
    return _source(s, x)


@router.delete("/sources/{sid}", status_code=204)
def delete_source(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> None:
    x = s.get(Source, sid)
    if x is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    ids = [str(i) for i in s.scalars(select(Document.id).where(Document.source_id == sid))]
    s.delete(x)
    s.flush()
    from ..search.index import get_index
    get_index().replace_many({i: [] for i in ids})  # no pages = removed from the index
    audit.record(s, p.id, "source.delete", str(sid), name=x.name)


@router.post("/sources/{sid}/test")
def test_source(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    x = s.get(Source, sid)
    if x is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    try:
        h = asyncio.run(instance(x).test_connection())
    except Exception as exc:  # noqa: BLE001 - shown to the admin, never with secrets
        return {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    x.last_status = ("ok: " if h.ok else "Fehler: ") + (h.detail or "")
    return {"ok": h.ok, "detail": h.detail}


@router.post("/sources/{sid}/sync")
def sync_source(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    if s.get(Source, sid) is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    require_indexing(s)
    jid = jobs.enqueue(s, kind="sources.sync", payload={"source_id": str(sid)}, actor_id=str(p.id),
                       idempotency_key=f"sync:{sid}:now:{datetime.now(UTC).strftime('%Y%m%dT%H%M')}")
    return {"job_id": str(jid) if jid else None, "queued": jid is not None}


class SourceCheck(BaseModel):
    """Settings from the form that are not saved yet. ``source_id`` fills in stored secrets left empty in the form."""

    provider_id: str
    settings: dict[str, Any] = {}
    secrets: dict[str, str] = {}
    source_id: uuid.UUID | None = None


@router.post("/sources/check")
def check_source(body: SourceCheck, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Test a connection before saving it, so a wrong server or password shows up in the form, not after a sync."""
    secrets: dict[str, str] = {}
    if body.source_id:
        x = s.get(Source, body.source_id)
        if x is None or x.provider_id != body.provider_id:
            raise HTTPException(404, "Quelle nicht gefunden.")
        secrets = open_sealed(x.secrets_enc, f"source:{x.id}")
    secrets.update({k: v for k, v in body.secrets.items() if v})
    try:
        clean = _validate(body.provider_id, body.settings, secrets)
    except HTTPException as exc:
        return {"ok": False, "detail": exc.detail}
    cls = registry().get(body.provider_id)
    ctx = ProviderContext(instance_id=str(body.source_id or "check"), settings=cls.Settings.model_validate(clean),
                          secrets=secrets)
    try:
        h = asyncio.run(cls(ctx).test_connection())
    except Exception as exc:  # noqa: BLE001 - shown to the admin, never with secrets
        return {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    return {"ok": h.ok, "detail": h.detail}


@router.get("/sources/{sid}/folders")
def source_folders(sid: uuid.UUID, parent: str = "", s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    """Subfolders of ``parent`` as far as Dossra has listed them (from the documents table), for the folder rule
    picker. Empty until the first sync has run."""
    if s.get(Source, sid) is None:
        raise HTTPException(404, "Quelle nicht gefunden.")
    base = norm_prefix(parent)
    q = select(Document.rel_path).where(Document.source_id == sid)
    if base:
        q = q.where(Document.rel_path.startswith(base + "/", autoescape=True))
    counts: dict[str, int] = {}
    for rel in s.scalars(q):
        rest = rel[len(base) + 1:] if base else rel
        if "/" in rest:
            folder = f"{base}/{rest.split('/', 1)[0]}" if base else rest.split("/", 1)[0]
            counts[folder] = counts.get(folder, 0) + 1
    return [{"path": k, "name": k.rsplit("/", 1)[-1], "files": v} for k, v in sorted(counts.items())]


@router.get("/sources/{sid}/errors")
def source_errors(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    rows = s.scalars(select(Document).where(Document.source_id == sid, Document.status == "error")
                     .order_by(Document.rel_path).limit(500))
    return [{"id": str(d.id), "path": d.rel_path, "error": d.error} for d in rows]


# --- folder rules -------------------------------------------------------------------------------------------------

class RuleIn(BaseModel):
    source_id: uuid.UUID
    path_prefix: str
    groups: list[str]
    note: str | None = None


@router.get("/rules")
def list_rules(source_id: uuid.UUID | None = None, s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    q = select(AccessRule).order_by(AccessRule.path_prefix)
    if source_id:
        q = q.where(AccessRule.source_id == source_id)
    return [{"id": str(r.id), "source_id": str(r.source_id), "path": r.path_prefix, "groups": r.groups, "note": r.note}
            for r in s.scalars(q)]


@router.put("/rules")
def put_rule(body: RuleIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    prefix = norm_prefix(body.path_prefix)
    r = s.scalar(select(AccessRule).where(AccessRule.source_id == body.source_id, AccessRule.path_prefix == prefix))
    if r is None:
        r = AccessRule(source_id=body.source_id, path_prefix=prefix)
        s.add(r)
    r.groups, r.note = _groups(body.groups), body.note
    s.flush()
    request_refresh(s, body.source_id, actor_id=str(p.id))
    audit.record(s, p.id, "rule.set", str(r.id), path=prefix, groups=",".join(r.groups))
    return {"id": str(r.id)}


@router.delete("/rules/{rid}", status_code=204)
def delete_rule(rid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> None:
    r = s.get(AccessRule, rid)
    if r is None:
        raise HTTPException(404, "Regel nicht gefunden.")
    s.delete(r)
    request_refresh(s, r.source_id, actor_id=str(p.id))
    audit.record(s, p.id, "rule.delete", str(rid), path=r.path_prefix)


# --- jobs, schedules, index ---------------------------------------------------------------------------------------

@router.get("/jobs")
def list_jobs(status: str | None = None, limit: int = 100, s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    q = select(Job).order_by(Job.created_at.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Job.status == status)
    return [{"id": str(j.id), "kind": j.kind, "status": j.status, "attempts": j.attempts, "created": j.created_at.isoformat(),
             "finished": j.finished_at.isoformat() if j.finished_at else None, "result": j.result,
             "error": (j.last_error or "")[:500] or None} for j in s.scalars(q)]


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    return {"ok": jobs.cancel(s, jid)}


class SchedulePatch(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = None
    cron: str | None = None


def _schedule(x: Schedule) -> dict:
    return {"id": str(x.id), "operation": x.operation, "label": x.label, "interval_seconds": x.interval_seconds,
            "cron": x.cron, "enabled": x.enabled, "next_run": x.next_run_at.isoformat(),
            "last_run": x.last_run_at.isoformat() if x.last_run_at else None, "status": x.last_status}


@router.get("/schedules")
def list_schedules(s: Session = DB, p: Principal = Depends(admin)) -> list[dict]:
    return [_schedule(x) for x in s.scalars(select(Schedule).order_by(Schedule.label))]


@router.patch("/schedules/{sid}")
def patch_schedule(sid: uuid.UUID, body: SchedulePatch, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    x = s.get(Schedule, sid)
    if x is None:
        raise HTTPException(404, "Zeitplan nicht gefunden.")
    ch = body.model_dump(exclude_unset=True)
    if "interval_seconds" in ch or "cron" in ch:
        iv, cr = ch.get("interval_seconds"), ch.get("cron")
        try:
            validate_timing(iv, cr)
        except ScheduleError as exc:
            raise HTTPException(422, str(exc)) from exc
        x.interval_seconds, x.cron = iv, cr
        x.next_run_at = first_run(iv, cr, datetime.now(UTC))
    if "enabled" in ch:
        x.enabled = ch["enabled"]
    audit.record(s, p.id, "schedule.update", str(x.id), fields=",".join(ch))
    return _schedule(x)


@router.post("/schedules/{sid}/run")
def run_schedule(sid: uuid.UUID, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    x = s.get(Schedule, sid)
    if x is None:
        raise HTTPException(404, "Zeitplan nicht gefunden.")
    jid = enqueue_now(s, x, actor_id=str(p.id))
    return {"job_id": str(jid) if jid else None, "queued": jid is not None}


@router.post("/index/rebuild")
def rebuild_index(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    jid = jobs.enqueue(s, kind="index.rebuild", actor_id=str(p.id),
                       idempotency_key=f"rebuild:{datetime.now(UTC).strftime('%Y%m%dT%H%M')}")
    audit.record(s, p.id, "index.rebuild")
    return {"queued": jid is not None}


@router.get("/status")
def status(s: Session = DB, p: Principal = Depends(admin)) -> dict:
    from ..search.index import get_index
    jobs_by = dict(s.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    return {"jobs": jobs_by, "index_docs": get_index().num_docs(), "handlers": jobs.registered_kinds()}
