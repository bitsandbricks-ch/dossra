"""Grundlagen (board "Idee 14"): norms, laws, own rules and contracts in one list with pack filters.

Built on the norm register (api/norms.py). Editing and uploads go through /api/norms; the list, the side panel and
the NAS path picker only read. Admins switch paid full text on or off for the office here
(/api/grundlagen-einstellungen). See docs/grundlagen.md.
"""

from __future__ import annotations

import uuid
from datetime import date
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.access import may_see
from ..core.auth import Principal
from ..core.models import NORM_PACKS, Alert, Document, Norm, NormPage, Watch
from ..modules import grundlagen as gl
from ..modules import projects as proj
from ..search.index import get_index
from ..search.service import Searcher
from .deps import DB, admin, principal
from .norms import _card

router = APIRouter(prefix="/api", tags=["grundlagen"])

PACK_ORDER = {k: i for i, k in enumerate(NORM_PACKS)}


def _open_alerts(s: Session, p: Principal, norm_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Alert]]:
    """Open alerts per entry, newest first. Project alerts only for projects this person can see."""
    if not norm_ids:
        return {}
    visible = {x.id for x in s.scalars(proj.visible_query(p))}
    out: dict[uuid.UUID, list[Alert]] = {}
    for a in s.scalars(select(Alert).where(Alert.norm_id.in_(norm_ids), Alert.resolved_at.is_(None))
                       .order_by(Alert.created_at.desc())):
        if a.project_id is None or a.project_id in visible:
            out.setdefault(a.norm_id, []).append(a)
    return out


def _note(n: Norm, alerts: list[Alert], today: date) -> str | None:
    """The one line under the title: a deadline coming up, else the newest open alert."""
    return gl.deadline_note(n, today) or (alerts[0].title if alerts else None)


class GrundlagenSettings(BaseModel):
    paid_full_text: bool


@router.get("/grundlagen-einstellungen")
def get_settings(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    return gl.get_settings(s)


@router.put("/grundlagen-einstellungen")
def put_settings(body: GrundlagenSettings, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """paid_full_text off: every paid standard goes back to register-only (its text leaves the index, links stay)."""
    out = gl.save_settings(s, paid_full_text=body.paid_full_text, actor_id=p.id)
    audit.record(s, p.id, "grundlagen.settings", "grundlagen", paid_full_text=str(body.paid_full_text))
    return out


@router.get("/grundlagen-pfade")
def nas_paths(q: str = Query("", max_length=200), s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Picker for "Datei oder Ordner auf dem NAS": files and folders whose path contains `q`, from the index, only
    what this person may see. Folders come with how many visible files they hold."""
    if len(q.strip()) < 2:
        return []
    like = "%" + q.strip().lower().replace("%", "").replace("_", "") + "%"
    docs = [d for d in s.scalars(select(Document).where(func.lower(Document.rel_path).like(like))
                                 .order_by(Document.rel_path).limit(500)) if may_see(p.nas_groups, d.groups)]
    needle = q.strip().lower()
    folders: dict[str, int] = {}
    for d in docs:
        parts = d.rel_path.split("/")[:-1]
        for i in range(len(parts)):
            folder = "/".join(parts[:i + 1])
            if needle in folder.lower():
                folders[folder] = folders.get(folder, 0) + 1
    out = [{"path": f, "kind": "ordner", "files": c} for f, c in sorted(folders.items())[:10]]
    out += [{"path": d.rel_path, "kind": "datei", "files": 1} for d in docs if needle in d.rel_path.lower()][:20]
    return out


@router.get("/grundlagen")
def list_grundlagen(q: str | None = Query(None, max_length=200), paket: str | None = None,
                    status: str | None = None, herausgeber: str | None = Query(None, max_length=60),
                    zitiert: str | None = Query(None, pattern="^(ja|nein)$"),
                    s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Rows for the list, plus how many entries each pack and each provider (publisher) has under the same text,
    status and "zitiert" filter. `herausgeber` narrows to one provider (SIA, VKF, Fedlex, a canton ...)."""
    query = select(Norm)
    if q:
        like = f"%{q.lower()}%"
        query = query.where(or_(func.lower(Norm.code).like(like), func.lower(Norm.title).like(like),
                                func.lower(func.array_to_string(Norm.keywords, " ")).like(like)))
    if status:
        query = query.where(Norm.status == status)
    else:  # one row per norm: an edition that has a newer one shows only when you filter by its status
        query = query.where(Norm.replaced_by_id.is_(None))
    norms = sorted(s.scalars(query), key=lambda n: (PACK_ORDER.get(n.pack, 99), n.code, n.edition))
    cited = gl.count_citations(sorted({n.code for n in norms}), list(p.nas_groups), proj.hidden_numbers(s, p))
    if zitiert == "ja":
        norms = [n for n in norms if cited.get(n.code)]
    elif zitiert == "nein":
        norms = [n for n in norms if not cited.get(n.code)]
    packs = {k: 0 for k in NORM_PACKS}
    for n in norms:
        packs[n.pack] = packs.get(n.pack, 0) + 1
    total = len(norms)
    if paket:
        norms = [n for n in norms if n.pack == paket]
    publishers: dict[str, int] = {}
    for n in norms:  # providers within the chosen pack, so the menu offers only what can match
        publishers[n.publisher] = publishers.get(n.publisher, 0) + 1
    if herausgeber:
        norms = [n for n in norms if n.publisher == herausgeber]
    alerts = _open_alerts(s, p, [n.id for n in norms])
    today = date.today()
    rows = [{"id": str(n.id), "code": n.code, "edition": n.edition, "title": n.title, "publisher": n.publisher,
             "pack": n.pack, "status": n.status, "text": gl.text_mode(n), "verified": n.verified,
             "cited": cited.get(n.code, 0), "note": _note(n, alerts.get(n.id, []), today),
             "deadline": n.deadline.isoformat() if n.deadline else None}
            for n in norms]
    return {"total": total, "packs": packs, "publishers": dict(sorted(publishers.items(), key=lambda kv: kv[0].lower())),
            "rows": rows}


def _host(url: str | None) -> str | None:
    if not url:
        return None
    host = urlparse(url).hostname or ""
    return host.removeprefix("www.") or None


@router.get("/grundlagen/{nid}")
def get_grundlage(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """One entry for the side panel: where it comes from, editions, open alerts and the files that cite it."""
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Eintrag nicht gefunden.")
    card = _card(n)
    previous = s.scalars(select(Norm).where(Norm.replaced_by_id == n.id)).first()
    newer = s.get(Norm, n.replaced_by_id) if n.replaced_by_id else None

    # The full text: the uploaded copy, a NAS file or folder (only what this person may see), or a public link.
    file_id, folder = None, None
    if card["file_path"]:
        kind, docs = gl.nas_documents(s, card["file_path"])
        seen = [d for d in docs if may_see(p.nas_groups, d.groups)]
        if kind == "datei" and seen:
            file_id = str(seen[0].id)
        elif kind == "ordner" and seen:
            folder = {"path": card["file_path"].strip("/"), "source_id": str(seen[0].source_id), "files": len(seen)}
    if n.upload_name:
        source = "Eigene Kopie (hochgeladen)"
    else:
        source = _host(card["full_text_url"]) or ("Büroablage" if card["file_path"] else None) or _host(n.viewer_url)

    r = Searcher(get_index()).search(gl.citation_query(n.code), groups=list(p.nas_groups),
                                     hidden_projects=proj.hidden_numbers(s, p), limit=5, with_norms=False)
    ids = [uuid.UUID(h.doc_id) for h in r.hits]
    docs = {d.id: d for d in s.scalars(select(Document).where(Document.id.in_(ids)))} if ids else {}
    files = []
    for h in r.hits:
        d = docs.get(uuid.UUID(h.doc_id))
        if d is None or not may_see(p.nas_groups, d.groups):
            continue
        files.append({"id": h.doc_id, "name": d.title or d.name, "file_name": d.name, "ext": d.ext,
                      "where": gl.cited_where(h.snippet, h.page_label), "page": h.page or None})
    # The NAS files the indexed text was read from (a linked file or folder), only those this person may see.
    text_files = []
    rows = s.execute(select(NormPage.document_id, func.count()).where(NormPage.norm_id == n.id,
                                                                     NormPage.document_id.is_not(None))
                     .group_by(NormPage.document_id)).all()
    if rows:
        tdocs = {d.id: d for d in s.scalars(select(Document).where(Document.id.in_([r[0] for r in rows])))}
        text_files = sorted(({"id": str(d.id), "name": d.name, "path": d.rel_path, "pages": c}
                             for doc_id, c in rows if (d := tdocs.get(doc_id)) and may_see(p.nas_groups, d.groups)),
                            key=lambda x: x["path"])
    alerts = _open_alerts(s, p, [n.id]).get(n.id, [])
    watched = s.scalar(select(func.count()).select_from(Watch).where(Watch.norm_id == n.id)) or 0
    return {**card, "pack_label": gl.PACK_LABELS.get(n.pack, n.pack), "source": source, "file_id": file_id,
            "folder": folder, "text_files": text_files,
            "document_url": f"/api/grundlagen/{n.id}/dokument" if gl.document_path(n) else None,
            "upload_url": f"/api/norms/{n.id}/datei" if gl.has_upload(n) else None,
            "previous": f"{previous.code} {previous.edition}" if previous else None,
            "newer": {"id": str(newer.id), "edition": newer.edition} if newer else None,
            "cited": {"count": r.total_documents, "files": files},
            "alerts": [{"id": str(a.id), "title": a.title, "kind": a.kind} for a in alerts],
            "note": _note(n, alerts, date.today()), "watched": watched > 0}


@router.get("/grundlagen/{nid}/dokument")
def document(nid: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> FileResponse:
    """The entry's PDF to show inline: the office's uploaded copy, or the kept copy of its public link (VKF)."""
    n = s.get(Norm, nid)
    path = gl.document_path(n) if n is not None else None
    if path is None:
        raise HTTPException(404, "Kein Dokument zum Anzeigen.")
    name = n.upload_name if path == gl.upload_path(n.id) else f"{n.code} {n.edition}.pdf"
    return FileResponse(path, media_type="application/pdf", filename=name, content_disposition_type="inline",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/grundlagen/{nid}/seiten")
def text_pages(nid: uuid.UUID, von: int = Query(1, ge=1), anzahl: int = Query(20, ge=1, le=100), s: Session = DB,
               p: Principal = Depends(principal)) -> dict:
    """The full text Dossra holds for the entry, page by page. Pages read from a NAS file only for people whose NAS
    groups may see that file."""
    n = s.get(Norm, nid)
    if n is None:
        raise HTTPException(404, "Eintrag nicht gefunden.")
    pages = list(s.scalars(select(NormPage).where(NormPage.norm_id == n.id).order_by(NormPage.page_no)))
    doc_ids = {x.document_id for x in pages if x.document_id}
    groups = dict(s.execute(select(Document.id, Document.groups).where(Document.id.in_(doc_ids))).all()) if doc_ids \
        else {}
    visible = [x for x in pages if x.document_id is None or may_see(p.nas_groups, groups.get(x.document_id) or [])]
    part = visible[von - 1:von - 1 + anzahl]
    return {"total": len(visible), "hidden": len(pages) - len(visible), "edition": n.edition,
            "pages": [{"no": x.page_no, "label": x.label, "text": x.text,
                       "file_id": str(x.document_id) if x.document_id else None} for x in part]}
