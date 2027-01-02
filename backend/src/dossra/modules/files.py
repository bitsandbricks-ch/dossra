"""The file details page: which project a file belongs to, search inside one file, and the preview.

Permissions are checked by the caller (api/files.py) before anything here runs. Office files are turned into a PDF
with LibreOffice (``soffice``) when it is installed; the PDF is cached in ``DATA_DIR/previews`` and rebuilt when the
file changes. Without LibreOffice the page shows the extracted text instead. IFC models go to the browser as they
are (web-ifc draws them in 3D there). DXF drawings are drawn as SVG with ezdxf, cached the same way.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.access import norm_prefix, under
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Document, DocumentPage, Project, ProjectFolder
from . import projects as proj

PDF_EXTS = {"pdf"}
OFFICE_EXTS = {"doc", "docx", "odt", "rtf", "xls", "xlsx", "ods", "ppt", "pptx", "odp"}
# Images a browser can show as they are. TIFF is not one of them, so it falls back to the text view.
IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "webp", "svg"}
MODEL_EXTS = {"ifc"}
DRAWING_EXTS = {"dxf"}
# Videos the browser plays itself (H.264/HEVC in mp4/mov, VP9/AV1 in webm). mkv and avi only show their details.
VIDEO_MIME = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/mp4", "webm": "video/webm"}
CONVERT_TIMEOUT_S = 120
# Downloads are read into memory by the connector; large plan sets above this are refused with a clear message.
DOWNLOAD_MAX_MB = 500

_convert_lock = threading.Lock()  # one LibreOffice run at a time; it is heavy and the office is small


# --- project ----------------------------------------------------------------------------------------------------------

def project_of(s: Session, p: Principal, d: Document) -> Project | None:
    """The project whose linked folder holds this file (longest folder wins), if this person may see the project."""
    best: tuple[int, uuid.UUID] | None = None
    for f in s.scalars(select(ProjectFolder).where(ProjectFolder.source_id == d.source_id)):
        if under(d.rel_path, f.path_prefix):
            depth = len(norm_prefix(f.path_prefix))
            if best is None or depth > best[0]:
                best = (depth, f.project_id)
    return proj.get_visible(s, p, best[1]) if best else None


# --- preview kind -----------------------------------------------------------------------------------------------------

def soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def preview_kind(d: Document) -> str:
    """How the page shows the file: 'pdf' (pdf.js), 'model' (IFC in 3D), 'drawing' (DXF as SVG), 'image', 'video'
    (player), or 'text' (the extracted pages)."""
    ext = d.ext.lower()
    if ext in VIDEO_MIME:
        return "video"
    if ext in MODEL_EXTS:
        return "model"
    if ext in DRAWING_EXTS:
        return "drawing"
    if ext in PDF_EXTS:
        return "pdf"
    if ext in OFFICE_EXTS and soffice():
        return "pdf"
    if ext in IMAGE_EXTS:
        return "image"
    return "text"


def preview_source(d: Document) -> str:
    """Where the preview PDF comes from: the original file, or a copy LibreOffice made."""
    return "original" if d.ext.lower() in PDF_EXTS else "converted"


def _cache_path(d: Document, suffix: str = "pdf") -> Path:
    stamp = int(d.mtime.timestamp())
    return get_settings().data_dir / "previews" / f"{d.id}-{stamp}-{d.size}.{suffix}"


def cached_pdf(d: Document) -> Path | None:
    p = _cache_path(d)
    return p if p.exists() else None


def cached_svg(d: Document) -> Path | None:
    p = _cache_path(d, "svg")
    return p if p.exists() else None


def cached_video(d: Document) -> Path | None:
    p = _cache_path(d, d.ext.lower())
    return p if p.exists() else None


def cache_video(d: Document, data: bytes) -> Path:
    """Keep a copy of a video in the preview folder, so the player can jump around in it (HTTP range requests) without
    reading the whole file from the NAS again for every jump. Replaced when the file changes."""
    target = _cache_path(d, d.ext.lower())
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    _drop_old(d, target)
    return target


def _drop_old(d: Document, keep: Path) -> None:
    for old in keep.parent.glob(f"{d.id}-*.{keep.suffix.lstrip('.')}"):
        if old != keep:
            old.unlink(missing_ok=True)


# The names _cache_path makes: <document id>-<mtime>-<size>.<ext>, also with .part at the end while being written.
_PREVIEW_NAME = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})--?\d+-\d+\.")


def drop_orphan_previews(s: Session) -> int:
    """Delete previews of files Dossra no longer knows (deleted on the source, or the source was removed). Previews
    that exist are listed before the documents are read, so one made meanwhile for a new file is never touched."""
    folder = get_settings().data_dir / "previews"
    if not folder.is_dir():
        return 0
    by_id: dict[uuid.UUID, list[Path]] = {}
    for path in folder.iterdir():
        if m := _PREVIEW_NAME.match(path.name):
            by_id.setdefault(uuid.UUID(m[1]), []).append(path)
    known = set(s.scalars(select(Document.id)))
    gone = [path for doc_id, paths in by_id.items() if doc_id not in known for path in paths]
    for path in gone:
        path.unlink(missing_ok=True)
    return len(gone)


def dxf_to_svg(d: Document, data: bytes) -> Path:
    """DXF -> SVG (model space, black lines on white), cached until the file changes. Raises RuntimeError (German)."""
    import io

    from ezdxf import recover
    from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.lldxf.const import DXFStructureError

    target = _cache_path(d, "svg")
    try:
        doc, _ = recover.read(io.BytesIO(data))
        backend = svg.SVGBackend()
        cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK, lineweight_scaling=0.5)
        Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace())
        text = backend.get_string(layout.Page(0, 0, layout.Units.mm, margins=layout.Margins.all(5)))
    except (DXFStructureError, ValueError) as exc:
        raise RuntimeError("Vorschau nicht möglich: Die DXF-Datei ist beschädigt.") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _drop_old(d, target)
    return target


def convert_to_pdf(d: Document, data: bytes) -> Path:
    """Office file -> PDF with LibreOffice, cached until the file changes. Raises RuntimeError with a German text."""
    target = _cache_path(d)
    exe = soffice()
    if exe is None:
        raise RuntimeError("Vorschau nicht möglich: LibreOffice ist auf dem Server nicht installiert.")
    with _convert_lock:
        if target.exists():  # someone else converted it while we waited
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="dossra-preview-") as tmp:
            src = Path(tmp) / f"datei.{d.ext.lower()}"
            src.write_bytes(data)
            # Own profile folder per run, so a stuck profile never blocks the next conversion.
            cmd = [exe, f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--norestore", "--nolockcheck",
                   "--convert-to", "pdf", "--outdir", tmp, str(src)]
            try:
                subprocess.run(cmd, capture_output=True, timeout=CONVERT_TIMEOUT_S, check=False)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Vorschau nicht möglich: Die Umwandlung hat zu lange gedauert.") from exc
            out = Path(tmp) / "datei.pdf"
            if not out.exists():
                raise RuntimeError("Vorschau nicht möglich: LibreOffice konnte die Datei nicht umwandeln.")
            shutil.move(str(out), target)
            _drop_old(d, target)  # older versions of this file
    return target


# --- small picture for the result card ---------------------------------------------------------------------------------

THUMB_IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "webp", "tif", "tiff"}
THUMB_MAX_MB = 100
THUMB_TIMEOUT_S = 20
_thumb_slots = threading.BoundedSemaphore(2)  # a page of results asks for many at once


def thumb_kind(d: Document) -> str | None:
    """"pdf" or "image", or None when the file has no picture. An Office file has one once somebody has opened its
    preview: converting every file of a result list would keep LibreOffice busy for minutes."""
    ext = d.ext.lower()
    if ext in THUMB_IMAGE_EXTS:
        return "image"
    return "pdf" if ext in PDF_EXTS or (ext in OFFICE_EXTS and cached_pdf(d)) else None


def cached_thumb(d: Document) -> Path | None:
    """The picture, or an empty file when this version of the file could not be drawn."""
    p = _cache_path(d, "webp")
    return p if p.exists() else None


def make_thumb(d: Document, kind: str, data: bytes) -> Path:
    """Draw the first page or the picture, cached until the file changes. A failure is kept as an empty file, so a
    broken file is not tried again with every search."""
    target = _cache_path(d, "webp")
    target.parent.mkdir(parents=True, exist_ok=True)
    with _thumb_slots, tempfile.TemporaryDirectory(prefix="dossra-thumb-") as tmp:
        src, out = Path(tmp) / "datei", Path(tmp) / "bild.webp"
        src.write_bytes(data)
        try:
            done = subprocess.run([sys.executable, "-m", "dossra.thumbnail", kind, str(src), str(out)], capture_output=True,
                                  timeout=THUMB_TIMEOUT_S, check=False).returncode == 0
        except subprocess.TimeoutExpired:
            done = False
        part = target.with_name(f"{target.name}.{uuid.uuid4().hex}.part")
        part.write_bytes(out.read_bytes() if done and out.exists() else b"")
        part.replace(target)
    _drop_old(d, target)
    return target


# --- search inside one file -------------------------------------------------------------------------------------------

_OPERATORS = {"und", "and", "oder", "or", "nicht", "not"}
SNIPPET_CHARS = 45  # on each side of the match


def search_terms(q: str) -> list[str]:
    """The words and "phrases" of a query, without operators, fields, brackets, * and ~. Lower case, NFC."""
    q = unicodedata.normalize("NFC", q)
    terms = [m.strip() for m in re.findall(r'"([^"]+)"', q)]
    rest = re.sub(r'"[^"]*"?', " ", q)
    for word in re.split(r"\s+", rest):
        word = word.split(":", 1)[-1] if ":" in word else word  # projekt:2401 -> 2401
        word = word.strip("()*~-+.,;!?").strip()
        if word and word.lower() not in _OPERATORS:
            terms.append(word)
    out: list[str] = []
    for t in terms:
        t = t.lower()
        if len(t) >= 2 and t not in out:
            out.append(t)
    return out


@dataclass
class PageHit:
    page_no: int
    label: str
    count: int
    snippet: str  # escaped text, matches wrapped in <b>…</b> (same as /api/search)


def _snippet(text: str, start: int, end: int) -> str:
    a, b = max(0, start - SNIPPET_CHARS), min(len(text), end + SNIPPET_CHARS)
    before, match, after = text[a:start], text[start:end], text[end:b]
    clean = lambda s: html.escape(re.sub(r"\s+", " ", s))  # noqa: E731
    return ("…" if a > 0 else "") + clean(before) + "<b>" + clean(match) + "</b>" + clean(after) + ("…" if b < len(text) else "")


def search_in_file(s: Session, doc_id: uuid.UUID, q: str, max_pages: int = 500) -> tuple[list[str], list[PageHit]]:
    """Every page of one file that contains a search term, with the number of matches and the first match in context.

    Works on the text Dossra extracted (OCR for scans), so it also finds words in scans that have no text layer."""
    terms = search_terms(q)
    if not terms:
        return [], []
    pattern = re.compile("|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)), re.IGNORECASE)
    hits: list[PageHit] = []
    rows = s.execute(select(DocumentPage.page_no, DocumentPage.label, DocumentPage.text)
                     .where(DocumentPage.document_id == doc_id).order_by(DocumentPage.page_no))
    for page_no, label, text in rows:
        text = unicodedata.normalize("NFC", text or "")
        found = list(pattern.finditer(text))
        if found:
            first = found[0]
            hits.append(PageHit(page_no, label or str(page_no), len(found), _snippet(text, first.start(), first.end())))
            if len(hits) >= max_pages:
                break
    return terms, hits
