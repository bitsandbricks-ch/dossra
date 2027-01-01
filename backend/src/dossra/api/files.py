"""The file details page: details, search inside the file, preview and download.

Every call checks the NAS groups first. A file someone may not see answers 404, never 403, so the page never reveals
that a file exists. Preview and download are read through the source with Dossra's read-only account.
"""

from __future__ import annotations

import asyncio
import mimetypes
import uuid
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.access import EVERYONE, may_see
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import DOC_INDEXED, Document, DocumentPage, Source
from ..modules import files, start, tags
from ..providers.runtime import instance
from ..providers.sdk import ProviderError
from .deps import DB, principal

router = APIRouter(prefix="/api/files", tags=["files"])

# The browser may show the file but never run anything in it (scripts in PDFs, SVG or HTML).
_SAFE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox", "Cache-Control": "private, no-store"}


def _visible(s: Session, p: Principal, doc_id: uuid.UUID) -> Document:
    d = s.get(Document, doc_id)
    if d is None or not may_see(p.nas_groups, d.groups):
        raise HTTPException(404, "Nicht gefunden.")
    return d


def _read(s: Session, d: Document, max_mb: int) -> bytes:
    if d.size > max_mb * 1024 * 1024:
        raise HTTPException(413, f"Datei zu gross für die Anzeige im Browser (über {max_mb} MB). Öffne sie im Finder.")
    src = s.get(Source, d.source_id)
    try:
        return asyncio.run(instance(src).read_file(d.ref, max_mb * 1024 * 1024))
    except ProviderError as exc:
        raise HTTPException(502, f"Datei nicht lesbar: {exc}") from exc


def _disposition(kind: str, name: str) -> str:
    return f"{kind}; filename*=UTF-8''{quote(name)}"


@router.get("/{doc_id}")
def details(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Everything the details page shows next to the viewer."""
    d = _visible(s, p, doc_id)
    start.remember_visit(s, p, d.id, datetime.now(UTC))  # Start page "Zuletzt geöffnet"
    src = s.get(Source, d.source_id)
    pr = files.project_of(s, p, d)
    kind = files.preview_kind(d)
    folder = d.rel_path.rsplit("/", 1)[0] if "/" in d.rel_path else ""
    # Search in the file only makes sense once Dossra has read some text (a scan without OCR text has none).
    has_text = d.status == DOC_INDEXED and s.scalar(select(exists().where(
        DocumentPage.document_id == d.id, func.length(func.trim(DocumentPage.text)) > 0)))
    return {
        "id": str(d.id), "name": d.name, "title": d.title, "ext": d.ext, "size": d.size,
        "modified": d.mtime.isoformat(), "path": d.rel_path, "folder": folder,
        "source": {"id": str(src.id), "name": src.name, "provider": src.provider_id} if src else None,
        "open_url": d.open_url,
        "project": {"id": str(pr.id), "number": pr.number, "name": pr.name, "phase": pr.phase} if pr else None,
        # Reading status: pending, processing, indexed, error, skipped; note says why (German).
        "status": d.status, "note": d.error, "ocr": d.ocr_used, "page_count": d.page_count,
        "searchable": bool(has_text),
        "indexed_at": d.indexed_at.isoformat() if d.indexed_at else None,
        "preview": {"kind": kind, "source": files.preview_source(d) if kind == "pdf" else None, "ready": _ready(d, kind)},
        # Facts for the details panel (extract/meta.py), the NAS groups that may open the file, and how many other
        # files the viewer can see have the same content (same SHA-256).
        "meta": d.meta or {},
        "visible_to": sorted(g for g in d.groups if g != EVERYONE) or (["alle"] if EVERYONE in d.groups else []),
        "copies": _copies(s, p, d),
        "tags": tags.of_document(s, d.id),
    }


def _copies(s: Session, p: Principal, d: Document) -> int:
    if not d.sha256:
        return 0
    return s.scalar(select(func.count()).select_from(Document).where(
        Document.sha256 == d.sha256, Document.id != d.id,
        Document.groups.overlap(list(p.nas_groups) + [EVERYONE]))) or 0


def _ready(d: Document, kind: str) -> bool:
    """False while a converted preview (Office -> PDF, DXF -> SVG) still has to be made: the first view is slower."""
    if kind == "pdf" and files.preview_source(d) == "converted":
        return files.cached_pdf(d) is not None
    if kind == "drawing":
        return files.cached_svg(d) is not None
    return True


@router.get("/{doc_id}/search")
def search_in_file(doc_id: uuid.UUID, q: str = Query("", max_length=500), s: Session = DB,
                   p: Principal = Depends(principal)) -> dict:
    """Pages of this file that contain the search words, from the extracted text (finds words in scans too)."""
    d = _visible(s, p, doc_id)
    terms, hits = files.search_in_file(s, d.id, q)
    return {"query": q, "terms": terms, "matches": sum(h.count for h in hits),
            "pages": [{"no": h.page_no, "label": h.label, "count": h.count, "snippet": h.snippet} for h in hits]}


@router.get("/{doc_id}/preview")
def preview(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> Response:
    """The file as the viewer shows it: the PDF itself, an Office file converted to PDF, an image, the IFC model
    (drawn in 3D by the browser), a DXF drawing as SVG, or a video (with range requests, so the player can seek)."""
    d = _visible(s, p, doc_id)
    kind = files.preview_kind(d)
    if kind == "text":
        raise HTTPException(404, "Für diesen Dateityp gibt es keine Vorschau. Der gelesene Text steht unten.")
    if kind == "pdf" and files.preview_source(d) == "converted":
        cached = files.cached_pdf(d)
        if cached is None:
            data = _read(s, d, get_settings().extract_max_mb)
            try:
                cached = files.convert_to_pdf(d, data)
            except RuntimeError as exc:
                raise HTTPException(422, str(exc)) from exc
        return FileResponse(cached, media_type="application/pdf", headers={
            **_SAFE_HEADERS, "Content-Disposition": _disposition("inline", d.name.rsplit(".", 1)[0] + ".pdf")})
    if kind == "drawing":
        cached = files.cached_svg(d)
        if cached is None:
            try:
                cached = files.dxf_to_svg(d, _read(s, d, get_settings().extract_max_mb))
            except RuntimeError as exc:
                raise HTTPException(422, str(exc)) from exc
        return FileResponse(cached, media_type="image/svg+xml", headers={
            **_SAFE_HEADERS, "Content-Disposition": _disposition("inline", d.name.rsplit(".", 1)[0] + ".svg")})
    if kind == "video":
        cached = files.cached_video(d) or files.cache_video(d, _read(s, d, files.DOWNLOAD_MAX_MB))
        return FileResponse(cached, media_type=files.VIDEO_MIME[d.ext.lower()], headers={
            **_SAFE_HEADERS, "Content-Disposition": _disposition("inline", d.name)})
    data = _read(s, d, get_settings().extract_max_mb)
    if kind == "model":
        return Response(data, media_type="application/octet-stream",
                        headers={**_SAFE_HEADERS, "Content-Disposition": _disposition("inline", d.name)})
    mime = "application/pdf" if kind == "pdf" else (mimetypes.guess_type(d.name)[0] or "application/octet-stream")
    return Response(data, media_type=mime, headers={**_SAFE_HEADERS, "Content-Disposition": _disposition("inline", d.name)})


@router.get("/{doc_id}/thumb")
def thumb(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> Response:
    """The small picture on the result card: the first page or the image. 404 when there is none."""
    d = _visible(s, p, doc_id)
    picture = files.cached_thumb(d)
    kind = files.thumb_kind(d)
    if picture is None and kind is not None and d.size <= files.THUMB_MAX_MB * 1024 * 1024:
        pdf = files.cached_pdf(d) if d.ext.lower() in files.OFFICE_EXTS else None
        picture = files.make_thumb(d, kind, pdf.read_bytes() if pdf else _read(s, d, files.THUMB_MAX_MB))
    if picture is None or picture.stat().st_size == 0:
        raise HTTPException(404, "Kein Bild für diese Datei.")
    return FileResponse(picture, media_type="image/webp", headers=_SAFE_HEADERS)


@router.get("/{doc_id}/download")
def download(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> Response:
    """The original file as a download. Written to the audit trail."""
    d = _visible(s, p, doc_id)
    data = _read(s, d, files.DOWNLOAD_MAX_MB)
    audit.record(s, p.id, "file.download", str(d.id), path=d.rel_path)
    return Response(data, media_type="application/octet-stream",
                    headers={**_SAFE_HEADERS, "Content-Disposition": _disposition("attachment", d.name)})
