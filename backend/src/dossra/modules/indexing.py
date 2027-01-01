"""Jobs that keep the index in step with the sources.

- ``sources.sync_all`` (schedule) enqueues ``sources.sync`` for every enabled source.
- ``sources.sync`` lists the source through its provider, records new, changed and deleted files, and enqueues
  ``index.process_pending``.
- ``index.process_pending`` reads pending files (text, OCR), stores their pages and writes them to the index, in
  batches; it re-enqueues itself while work is left.
- ``index.refresh_meta`` re-applies groups and project labels after folder rules or project folders change, from the
  stored text, without reading the NAS again.
- ``index.rebuild`` rebuilds the whole index from the database (after an upgrade or a lost volume).
- ``index.hash_missing`` computes the SHA-256 content hash of files that don't have one yet (files indexed before
  hashes existed). New and changed files get theirs in ``index.process_pending``. See docs/duplicates.md.
- ``index.read_facts`` reads the facts for the details panel (author, page format, camera, see extract/meta.py) of
  files indexed before they existed or before ``FACTS_VERSION`` was raised: no OCR, the search index stays as it is.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import logging
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, delete, func, select, text, update
from sqlalchemy.orm import Session

from ..core import joblog, jobs
from ..core.access import groups_for, under
from ..core.config import get_settings
from ..core.db import session_scope
from ..core.jobs import JobContext, PermanentJobError
from ..core.models import (
    DOC_ERROR,
    DOC_INDEXED,
    DOC_PENDING,
    NO_HASH,
    AccessRule,
    Document,
    DocumentPage,
    Norm,
    NormPage,
    Project,
    ProjectFolder,
    Source,
)
from ..extract import IMAGE_EXT, READ_ENDS, SUPPORTED, TEXT_EXT, VIDEO_READ_BYTES, ExtractError, Page, extract
from ..extract.filetype import SNIFF_BYTES, resolve
from ..extract.meta import FACTS_VERSION, PHOTO_FACTS, text_facts
from ..providers.runtime import instance
from ..providers.sdk import NotFound, ProviderError
from ..search.index import IndexDoc, get_index
from . import features, tags
from .licence import indexing_allowed

log = logging.getLogger("dossra.indexing")

BATCH = 25  # files per process_pending run, written to the index with one commit
# A file that could not be read is tried again when it changes, or after this long (a NAS read error can be
# temporary). Not on every sync: a broken or password-protected PDF would be read again every 15 minutes.
ERROR_RETRY = timedelta(days=1)
HASH_BATCH = 200
SYNC_LINES = 100  # per kind (new, changed, deleted): files named one by one in the sync job's log
DOC_PROCESSING = "processing"
SWITCHED_OFF = "Inhalt ausgeschaltet (System › Funktionen): nur Name und Ordner durchsuchbar"


# --- helpers ------------------------------------------------------------------------------------------------------

class SourceMeta:
    """Rules and project folders of one source, loaded once per batch."""

    def __init__(self, s: Session, source: Source) -> None:
        self.source = source
        self.rules = list(s.scalars(select(AccessRule).where(AccessRule.source_id == source.id)))
        self.folders = list(s.execute(select(ProjectFolder.path_prefix, Project.number)
                                      .join(Project, Project.id == ProjectFolder.project_id)
                                      .where(ProjectFolder.source_id == source.id)))

    def groups(self, rel_path: str) -> list[str]:
        return groups_for(rel_path, self.source.default_groups, self.rules)

    def projects(self, rel_path: str) -> list[str]:
        return sorted({num.lower() for prefix, num in self.folders if under(rel_path, prefix)})


def _index_docs(doc: Document, pages: list[DocumentPage], meta: SourceMeta) -> list[IndexDoc]:
    folder = doc.rel_path.rsplit("/", 1)[0] if "/" in doc.rel_path else ""
    base = {"kind": "file", "doc_id": str(doc.id), "title": doc.title or doc.name.rsplit(".", 1)[0].replace("_", " "),
            "name": doc.name, "path": folder, "groups": doc.groups, "mtime": doc.mtime, "ext": doc.ext,
            "source": str(doc.source_id), "projects": meta.projects(doc.rel_path),
            "rel_path": doc.rel_path}
    if not pages:
        return [IndexDoc(key=f"{doc.id}:0", content="", **base)]
    return [IndexDoc(key=f"{doc.id}:{p.page_no}", content=p.text, page=p.page_no, page_label=p.label, **base)
            for p in pages]


def push_documents(s: Session, doc_ids: Iterable[uuid.UUID], names_only: bool = False) -> int:
    """Write documents to the index from their stored pages. `names_only` writes just name, folder and file data
    (no text), for files that have not been read yet: they are findable by name right after a sync."""
    ids = list(doc_ids)
    if not ids:
        return 0
    docs = list(s.scalars(select(Document).where(Document.id.in_(ids))))
    metas: dict[uuid.UUID, SourceMeta] = {}
    batch: dict[str, list[IndexDoc]] = {}
    for d in docs:
        if d.source_id not in metas:
            metas[d.source_id] = SourceMeta(s, s.get(Source, d.source_id))
        pages = [] if names_only else list(s.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id)
                                                     .order_by(DocumentPage.page_no)))
        batch[str(d.id)] = _index_docs(d, pages, metas[d.source_id])
    get_index().replace_many(batch)
    return len(batch)


# --- sync ---------------------------------------------------------------------------------------------------------

@jobs.handler("sources.sync_all")
def sync_all(ctx: JobContext) -> dict:
    with session_scope() as s:
        if not indexing_allowed(s):
            log.warning("no valid licence: indexing paused, sources not synced (docs/licensing.md)")
            return {"skipped": "licence"}
        ids = list(s.scalars(select(Source.id).where(Source.enabled)))
        for sid in ids:
            jobs.enqueue(s, kind="sources.sync", payload={"source_id": str(sid)},
                         idempotency_key=f"sync:{sid}:{ctx.job_id}", dedupe_key=str(sid))
    return {"sources": len(ids)}


async def _list_all(provider) -> dict[str, object]:
    files: dict[str, object] = {}
    cursor = None
    while True:
        page = await provider.list_files(cursor=cursor)
        for f in page.items:
            files[f.ref] = f
        cursor = page.next_cursor
        if not cursor:
            return files


@jobs.handler("sources.sync")
def sync_source(ctx: JobContext) -> dict:
    sid = uuid.UUID(ctx.payload["source_id"])
    with session_scope() as s:
        if not indexing_allowed(s):
            log.warning("no valid licence: indexing paused, source %s not synced", sid)
            return {"skipped": "licence"}
        src = s.get(Source, sid)
        if src is None:
            raise PermanentJobError("Quelle gelöscht")
        provider = instance(src)
    joblog.step("Verbindung zur Quelle")
    health = asyncio.run(provider.test_connection())
    if not health.ok:
        with session_scope() as s:
            src = s.get(Source, sid)
            src.last_status = f"Fehler: {health.detail}"[:500]
        return {"skipped": health.detail}
    joblog.step("Dateien auflisten")
    try:
        files = asyncio.run(_list_all(provider))
    except ProviderError as exc:
        with session_scope() as s:
            s.get(Source, sid).last_status = f"Fehler: {exc}"[:500]
        raise
    joblog.step("Dateien vergleichen")
    joblog.progress(0, len(files))
    new = changed = removed = regrouped = 0
    listed: dict[str, list[str]] = {"Neu": [], "Geändert": [], "Gelöscht": []}
    added: list[Document] = []
    retry_before = datetime.now(UTC) - ERROR_RETRY
    with session_scope() as s:
        src = s.get(Source, sid)
        meta = SourceMeta(s, src)
        existing = {d.ref: d for d in s.scalars(select(Document).where(Document.source_id == sid))}
        for i, (ref, f) in enumerate(files.items(), 1):
            if i % 500 == 0:
                joblog.progress(i, len(files), f"{new} neu, {changed} geändert")
            groups = sorted(f.groups) if f.groups is not None else meta.groups(f.path)
            d = existing.get(ref)
            status = DOC_PENDING
            if d is None:
                d = Document(source_id=sid, ref=ref, rel_path=f.path, name=f.name, ext=f.ext, size=f.size,
                             mtime=f.modified_at, open_url=f.open_url, status=status, groups=groups)
                s.add(d)
                added.append(d)
                listed["Neu"].append(f.path)
                new += 1
            elif (d.size != f.size or abs((d.mtime - f.modified_at).total_seconds()) > 1
                  or (d.status == DOC_ERROR and (d.indexed_at is None or d.indexed_at < retry_before))):
                d.size, d.mtime, d.rel_path, d.name, d.ext = f.size, f.modified_at, f.path, f.name, f.ext
                d.open_url, d.groups, d.status, d.error = f.open_url, groups, status, None
                d.sha256 = None
                listed["Geändert"].append(f.path)
                changed += 1
            elif sorted(d.groups) != groups or d.rel_path != f.path:
                d.groups, d.rel_path, d.open_url = groups, f.path, f.open_url
                regrouped += 1
                if d.status == DOC_INDEXED:
                    d.status = "meta"
            d.mtime = f.modified_at  # also a change too small to read the file again: tags.keep_for_moved compares it
        gone_docs = [d for ref, d in existing.items() if ref not in files]
        gone = [d.id for d in gone_docs]
        listed["Gelöscht"] = [d.rel_path for d in gone_docs]
        tags.keep_for_moved(s, gone_docs, added)
        if gone:
            s.execute(delete(Document).where(Document.id.in_(gone)))
            removed = len(gone)
        # Files left in "processing" by a crashed worker go back to the queue. While a reading job runs, its files
        # are "processing" on purpose (until its index commit): putting them back would read them twice.
        if not _reading_job_running(s):
            s.execute(update(Document).where(Document.source_id == sid, Document.status == DOC_PROCESSING)
                      .values(status=DOC_PENDING))
        # New files are findable by name and folder at once; their text follows when they are read.
        s.flush()
        new_ids = [d.id for d in added]
        for i in range(0, len(new_ids), 500):
            push_documents(s, new_ids[i:i + 500], names_only=True)
        unchanged = len(files) - new - changed
        _log_sync(listed, unchanged=unchanged)
        src.last_sync_at = datetime.now(UTC)
        src.last_status = (f"{len(files)} Dateien, {new} neu, {changed} geändert, {removed} gelöscht, "
                           f"{unchanged} unverändert")
        _refresh_norm_texts(s, changed=listed["Geändert"] + listed["Neu"], touched=regrouped > 0 or bool(gone))
        joblog.step("Neue Dateien zum Indexieren einplanen")
        jobs.enqueue(s, kind="index.process_pending", idempotency_key=f"pending:after:{ctx.job_id}",
                     dedupe_key=jobs.ALL)
    for doc_id in gone:
        get_index().delete_document(str(doc_id))
    return {"files": len(files), "new": new, "changed": changed, "unchanged": unchanged, "removed": removed,
            "regrouped": regrouped}


def _refresh_norm_texts(s: Session, changed: list[str], touched: bool) -> None:
    """Grundlagen entries whose full text comes from a NAS file or folder follow it: new NAS groups or a deleted file
    reach the index at once (norms.reindex); a changed file is read again once its new text is in."""
    linked = s.execute(select(Norm.id, Norm.file_path).where(Norm.text_indexed.is_(True), Norm.file_path.is_not(None),
                                                             Norm.upload_name.is_(None))).all()
    if not linked:
        return
    hit = False
    for nid, path in linked:
        path = path.strip("/")
        if any(c == path or c.startswith(path + "/") for c in changed):
            hit = True
            s.get(Norm, nid).text_status = "wartet"
            jobs.enqueue(s, kind="grundlagen.load_text", payload={"norm_id": str(nid)}, dedupe_key=str(nid),
                         run_after=datetime.now(UTC) + timedelta(minutes=10))
    if touched or hit:
        jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)


def _log_sync(listed: dict[str, list[str]], unchanged: int) -> None:
    """One job-log line per new, changed or deleted file (up to SYNC_LINES of each), and a count of the rest."""
    for word, paths in listed.items():
        for path in sorted(paths)[:SYNC_LINES]:
            log.info("%s: %s", word, path)
        if len(paths) > SYNC_LINES:
            more = len(paths) - SYNC_LINES
            log.info("%s: %s weitere %s (nicht einzeln aufgeführt)", word, swiss(more), "Datei" if more == 1 else "Dateien")
    log.info("%s Dateien unverändert (nicht neu gelesen)", swiss(unchanged))


def swiss(n: int) -> str:
    return f"{n:,}".replace(",", "'")


def file_line(path: str, outcome: str, detail: str | None = None, level: int = logging.INFO) -> None:
    """The job-log line for one file: "Indexiert: Projekte/…/plan.pdf · 12 Seiten". Successes show as OK."""
    extra = joblog.OK if level == logging.INFO and outcome.startswith("Indexiert") else None
    log.log(level, "%s: %s%s", outcome, path, f" · {detail}" if detail else "", extra=extra)


# --- reading files ------------------------------------------------------------------------------------------------

def _reading_job_running(s: Session) -> bool:
    """True while an ``index.process_pending`` job runs (its lease has not run out)."""
    return bool(s.scalar(text("SELECT 1 FROM job WHERE kind = 'index.process_pending' AND status = 'running' "
                              "AND (lease_until IS NULL OR lease_until > now()) LIMIT 1")))


def read_order(ext: str) -> int:
    """Which files to read first, by file type: the quick ones, so that a big archive is searchable soon and a text
    file never waits behind hundreds of scans. 0: types Dossra does not read (name and folder only, nothing to
    fetch), 1: plain text (txt, csv, md, ...), 2: Office, IFC, DXF, 3: PDF (may need OCR), 4: images, videos and audio."""
    if ext not in SUPPORTED:
        return 0
    if ext in TEXT_EXT:
        return 1
    if ext == "pdf":
        return 3
    if ext in IMAGE_EXT or ext in READ_ENDS:
        return 4
    return 2


def _claim_pending(limit: int) -> list[uuid.UUID]:
    """Take the next files to read: metadata refreshes first, then by file type (read_order), newest first."""
    with session_scope() as s:
        rows = s.execute(text(
            "UPDATE document SET status = 'processing' WHERE id IN (SELECT id FROM document WHERE status IN "
            "('pending', 'meta') ORDER BY status DESC, "
            "CASE WHEN ext = ANY(:text_ext) THEN 1 WHEN ext = 'pdf' THEN 3 WHEN ext = ANY(:media_ext) THEN 4 "
            "WHEN ext = ANY(:supported) THEN 2 ELSE 0 END, "  # read_order() in SQL
            "mtime DESC FOR UPDATE SKIP LOCKED LIMIT :n) RETURNING id"),
            {"n": limit, "text_ext": sorted(TEXT_EXT), "media_ext": sorted(IMAGE_EXT | READ_ENDS),
             "supported": sorted(SUPPORTED)}).scalars().all()
    return list(rows)


def _process_one(doc_id: uuid.UUID, meta_only: bool) -> str | None:
    """Read one file, extract its text and store the pages in the database. Runs in a worker thread.

    Returns the status the document gets once it is in the index (indexed or error), or None when the file is gone.
    The document stays "processing" until ``process_pending`` has written the batch to the index."""
    if meta_only:  # only groups or path changed: the stored pages are written again as they are
        with session_scope() as s:
            path = s.scalar(select(Document.rel_path).where(Document.id == doc_id))
        if path is not None:
            file_line(path, "Indexiert", "nur Rechte oder Ordner geändert, Text unverändert")
        return DOC_INDEXED
    settings = get_settings()
    with session_scope() as s:
        d = s.get(Document, doc_id)
        if d is None:
            return None
        src = s.get(Source, d.source_id)
        provider = instance(src)
        ref, ext, size, rel_path = d.ref, d.ext, d.size, d.rel_path
        ocr_scans, ocr_images = src.ocr_enabled, src.ocr_images
        switches = features.get(s)  # System › Funktionen
    pages = []
    meta: dict = {}
    title = note = None
    ocr_used = False
    error = None
    status = DOC_INDEXED
    max_bytes = settings.extract_max_mb * 1024 * 1024
    digest = None
    try:
        if ext in READ_ENDS:  # videos and audio: read at both ends only (metadata), so no size limit
            if not features.reads(switches, ext)[0]:
                note = SWITCHED_OFF
            else:
                head, tail = asyncio.run(provider.read_ends(ref, size, VIDEO_READ_BYTES))
                ex = extract(head, ext, path=rel_path, tail=tail, size=size)
                pages, title, note, meta = ex.pages, ex.title, ex.note, ex.meta
        else:
            # The content decides how to read a file, the name is a hint (extract/filetype.py): a log without an
            # extension is read as text, a binary file named .txt is not.
            data = asyncio.run(provider.read_file(ref, max_bytes)) if ext in SUPPORTED and size <= max_bytes else None
            if data is not None:  # read whole: its hash for the duplicates page comes for free
                digest = hashlib.sha256(data).hexdigest()
            head = data if data is not None else asyncio.run(provider.read_ends(ref, size, SNIFF_BYTES))[0]
            as_ext, type_note = resolve(ext, head, SUPPORTED)
            # System › Funktionen: content that is switched off is found by name and folder only.
            read, ocr_on, photo_meta = features.reads(switches, as_ext or ext)
            if as_ext is None:
                note = type_note or "Nur Dateiname und Ordner durchsuchbar"
                if type_note:  # name and content disagree: a problem for the source browser
                    status = DOC_ERROR
            elif not read:
                note = SWITCHED_OFF
            elif size > max_bytes:
                note = "Datei zu gross: nur Name und Ordner durchsuchbar"
            else:
                if data is None:
                    data = asyncio.run(provider.read_file(ref, max_bytes))
                    digest = hashlib.sha256(data).hexdigest()
                # Images: metadata only, unless the source opts in to OCR for text in pictures.
                ocr = ocr_images if as_ext in IMAGE_EXT else ocr_scans
                ex = extract(data, as_ext, path=rel_path,
                             ocr=ocr and ocr_on and size <= settings.ocr_max_mb * 1024 * 1024,
                             languages=settings.ocr_languages, max_chars=settings.max_text_chars)
                pages, title, ocr_used, note = ex.pages, ex.title, ex.ocr_used, type_note or ex.note
                meta = {**text_facts([p for p in pages if p.label != "Bildinfo"]), **ex.meta}
                if not photo_meta:  # System › Funktionen: no camera, place or author of photos
                    pages = [p for p in pages if p.label != "Bildinfo"]
                    meta = {k: v for k, v in meta.items() if k not in PHOTO_FACTS}
    except NotFound:
        file_line(rel_path, "Nicht mehr vorhanden", "wird beim nächsten Abgleich entfernt")
        return None  # deleted meanwhile; the next sync removes it
    except ExtractError as exc:
        error, status = str(exc), DOC_ERROR
    except ProviderError as exc:
        error, status = f"Lesen fehlgeschlagen: {exc}", DOC_ERROR
    if digest is None:
        digest = file_hash(provider, ref, size)
    with session_scope() as s:
        d = s.get(Document, doc_id)
        if d is None:
            return None
        d.sha256 = digest
        s.execute(delete(DocumentPage).where(DocumentPage.document_id == doc_id))
        for i, p in enumerate(pages, 1):
            if p.text:
                s.add(DocumentPage(document_id=doc_id, page_no=i, label=p.label, text=p.text))
        d.title = title[:1000] if title else None
        d.page_count, d.ocr_used = len(pages), ocr_used
        d.meta = {**meta, "v": FACTS_VERSION}
        d.error = error or note
        d.indexed_at = datetime.now(UTC)
    _log_result(rel_path, ext, status, error, note, pages, ocr_used)
    return status


def _log_result(path: str, ext: str, status: str, error: str | None, note: str | None, pages: list,
                ocr_used: bool) -> None:
    """Say in the job log what happened to one file: indexed (pages, OCR), name only, skipped, or failed."""
    if status == DOC_ERROR:
        if error and error.startswith("Lesen fehlgeschlagen"):
            file_line(path, "Fehler", error, logging.ERROR)
        else:
            file_line(path, "Übersprungen", error, logging.WARNING)  # password, broken file: a hint, not a failure
        return
    if ext not in SUPPORTED:
        file_line(path, "Indexiert", f"nur Name und Ordner (.{ext or '?'} wird nicht gelesen)")
        return
    if note and not pages:
        file_line(path, "Indexiert", note)
        return
    parts = [f"{len(pages)} {'Seite' if len(pages) == 1 else 'Seiten'}" if pages else "kein Text gefunden"]
    if ocr_used:
        parts.append("Text per OCR erkannt")
    if note:
        parts.append(note)
    file_line(path, "Indexiert", ", ".join(parts))


def _process_safely(doc_id: uuid.UUID, meta_only: bool) -> str | None:
    """``_process_one``, but one bad file must not stop the batch: it is marked as an error instead."""
    try:
        return _process_one(doc_id, meta_only)
    except Exception as exc:  # noqa: BLE001
        with session_scope() as s:
            d = s.get(Document, doc_id)
            if d is not None:
                d.status, d.error = DOC_ERROR, f"{type(exc).__name__}: {exc}"[:1000]
                d.indexed_at = datetime.now(UTC)
                file_line(d.rel_path, "Fehler", f"{type(exc).__name__}: {exc}", logging.ERROR)
            else:
                log.error("document %s failed: %s", doc_id, exc)
        return None


@jobs.handler("index.process_pending")
def process_pending(ctx: JobContext) -> dict:
    """Read a batch of pending files, ``index_workers`` files at a time (OCR is the slow part), then write the whole
    batch to the index with one commit."""
    with session_scope() as s:
        if not indexing_allowed(s):
            log.warning("no valid licence: indexing paused, pending files wait")
            return {"skipped": "licence"}
        # Only one reading job runs at a time (dedupe key "all"), so a file still "processing" now was left by a run
        # that stopped mid-batch (server restart, crash): it is read again.
        left = s.execute(update(Document).where(Document.status == DOC_PROCESSING).values(status=DOC_PENDING)).rowcount
        if left:
            log.info("%s Dateien aus einem abgebrochenen Lauf werden neu gelesen", swiss(left))
        meta_ids = set(s.scalars(select(Document.id).where(Document.status == "meta")))
    ids = _claim_pending(BATCH)
    joblog.step("Dateien lesen und indexieren")
    done: dict[uuid.UUID, str] = {}
    with ThreadPoolExecutor(max_workers=max(1, get_settings().index_workers),
                            thread_name_prefix="dossra-extract") as pool:
        # Each file runs in a copy of this job's context, so its log lines land in the job log (core/joblog.py).
        futures = [pool.submit(contextvars.copy_context().run, _process_safely, doc_id, doc_id in meta_ids)
                   for doc_id in ids]
        for i, (doc_id, future) in enumerate(zip(ids, futures, strict=True)):
            joblog.progress(i, len(ids))
            status = future.result()
            if status is not None:
                done[doc_id] = status
    with session_scope() as s:
        push_documents(s, done)
        for status in (DOC_INDEXED, DOC_ERROR):
            batch = [doc_id for doc_id, st in done.items() if st == status]
            if batch:
                s.execute(update(Document).where(Document.id.in_(batch)).values(status=status))
    with session_scope() as s:
        if len(ids) == BATCH:
            jobs.enqueue(s, kind="index.process_pending", idempotency_key=f"pending:next:{ctx.job_id}",
                         dedupe_key=jobs.ALL)
        elif s.scalar(select(_missing_hash().exists())):
            jobs.enqueue(s, kind="index.hash_missing", idempotency_key=f"hash:after:{ctx.job_id}",
                         dedupe_key=jobs.ALL)
        elif s.scalar(select(_missing_facts().exists())):
            jobs.enqueue(s, kind="index.read_facts", idempotency_key=f"facts:after:{ctx.job_id}",
                         dedupe_key=jobs.ALL)
    skipped = sum(1 for st in done.values() if st == DOC_ERROR)
    return {"done": len(done) - skipped, "skipped": skipped, "failed": len(ids) - len(done), "more": len(ids) == BATCH}


# --- content hashes (duplicates) ----------------------------------------------------------------------------------

def file_hash(provider, ref: str, size: int) -> str | None:
    """SHA-256 of a file Dossra didn't read whole for its text. NO_HASH if it is too large or can't be read,
    None if it is gone (the next sync removes it)."""
    limit = get_settings().hash_max_mb * 1024 * 1024
    if size > limit:
        return NO_HASH
    try:
        return asyncio.run(provider.sha256(ref, limit))
    except NotFound:
        return None
    except ProviderError as exc:
        log.warning("could not hash %s: %s", ref, exc)
        return NO_HASH


def _missing_hash():
    """Files with content that were read before hashes existed (pending files get theirs when they are read)."""
    return select(Document.id).where(Document.sha256.is_(None), Document.size > 0,
                                     Document.status.notin_((DOC_PENDING, DOC_PROCESSING)))


@jobs.handler("index.hash_missing")
def hash_missing(ctx: JobContext) -> dict:
    with session_scope() as s:
        left = s.scalar(select(func.count()).select_from(_missing_hash().subquery())) or 0
        rows = s.execute(select(Document.id, Document.ref, Document.size, Document.source_id)
                         .where(Document.id.in_(_missing_hash().limit(HASH_BATCH)))).all()
        providers = {sid: instance(s.get(Source, sid)) for sid in {r.source_id for r in rows}}
    joblog.step("Prüfsummen berechnen")
    done = 0
    for i, r in enumerate(rows):
        joblog.progress(i, len(rows), f"noch {left - i} Dateien")
        digest = file_hash(providers[r.source_id], r.ref, r.size)
        with session_scope() as s:
            d = s.get(Document, r.id)
            if d is not None and d.sha256 is None and d.size == r.size:
                d.sha256 = NO_HASH if digest is None else digest
                done += 1
    more = len(rows) == HASH_BATCH
    if more:
        with session_scope() as s:
            jobs.enqueue(s, kind="index.hash_missing", idempotency_key=f"hash:next:{ctx.job_id}",
                         dedupe_key=jobs.ALL)
    else:
        with session_scope() as s:
            if s.scalar(select(_missing_facts().exists())):
                jobs.enqueue(s, kind="index.read_facts", idempotency_key=f"facts:after:{ctx.job_id}",
                             dedupe_key=jobs.ALL)
    return {"hashed": done, "more": more}


# --- file facts for the details panel (extract/meta.py) -------------------------------------------------------------

FACTS_BATCH = 50


def _missing_facts():
    """Read files whose facts are missing or from an older FACTS_VERSION (files read before the details panel)."""
    version = func.coalesce(Document.meta["v"].astext.cast(Integer), 0)
    return select(Document.id).where(Document.status == DOC_INDEXED, version < FACTS_VERSION,
                                     Document.ext.in_(sorted(SUPPORTED)))


@jobs.handler("index.read_facts")
def read_facts(ctx: JobContext) -> dict:
    """Read the facts (author, page format, camera ...) of files indexed before they existed. No OCR and no change
    to the text or the search index: only ``document.meta``."""
    with session_scope() as s:
        rows = s.execute(select(Document.id, Document.ref, Document.ext, Document.size, Document.source_id, Document.rel_path)
                         .where(Document.id.in_(_missing_facts().limit(FACTS_BATCH)))).all()
        providers = {sid: instance(s.get(Source, sid)) for sid in {r.source_id for r in rows}}
        switches = features.get(s)
    joblog.step("Angaben zu den Dateien lesen")
    max_bytes = get_settings().extract_max_mb * 1024 * 1024
    done = 0
    for i, r in enumerate(rows):
        joblog.progress(i, len(rows))
        facts: dict = {}
        try:
            facts = _facts_of(providers[r.source_id], r.ref, r.ext, r.size, r.rel_path, max_bytes, switches)
        except (NotFound, ProviderError, ExtractError) as exc:
            log.info("facts not read for %s: %s", r.rel_path, exc)
        except Exception as exc:  # noqa: BLE001 - one odd file must not stop the batch
            log.warning("facts failed for %s: %r", r.rel_path, exc)
        with session_scope() as s:
            d = s.get(Document, r.id)
            if d is None:
                continue
            pages = [Page(p.label or "", p.text) for p in s.scalars(select(DocumentPage).where(
                DocumentPage.document_id == r.id, DocumentPage.label != "Bildinfo"))]
            # OCR facts can only come from a full read: keep the ones an earlier read found.
            kept = {k: v for k, v in (d.meta or {}).items() if k in ("ocr_pages", "uncertain_pages")}
            d.meta = {**text_facts(pages), **kept, **facts, "v": FACTS_VERSION}
            done += 1
    more = len(rows) == FACTS_BATCH
    if more:
        with session_scope() as s:
            jobs.enqueue(s, kind="index.read_facts", idempotency_key=f"facts:next:{ctx.job_id}", dedupe_key=jobs.ALL)
    return {"files": done, "more": more}


def _facts_of(provider, ref: str, ext: str, size: int, rel_path: str, max_bytes: int, switches) -> dict:  # noqa: ANN001
    if ext in READ_ENDS:
        head, tail = asyncio.run(provider.read_ends(ref, size, VIDEO_READ_BYTES))
        facts = extract(head, ext, path=rel_path, tail=tail, size=size).meta
        as_ext = ext
    else:
        if size > max_bytes:
            return {}
        data = asyncio.run(provider.read_file(ref, max_bytes))
        as_ext, _ = resolve(ext, data, SUPPORTED)
        if as_ext is None:
            return {}
        facts = extract(data, as_ext, path=rel_path, ocr=False).meta
    if not features.reads(switches, as_ext)[2]:  # photo metadata switched off
        facts = {k: v for k, v in facts.items() if k not in PHOTO_FACTS}
    return facts


# --- metadata changes ---------------------------------------------------------------------------------------------

def reread_images(s: Session, source_id: uuid.UUID) -> int:
    """After "Text in Bildern erkennen" is switched on or off: read the source's images again. Returns how many."""
    n = s.execute(update(Document).where(Document.source_id == source_id, Document.ext.in_(sorted(IMAGE_EXT)),
                                         Document.status.notin_((DOC_PENDING, DOC_PROCESSING)))
                  .values(status=DOC_PENDING)).rowcount
    if n:
        jobs.enqueue(s, kind="index.process_pending", dedupe_key=jobs.ALL)
    return n


def request_refresh(s: Session, source_id: uuid.UUID | None = None, actor_id: str | None = None) -> None:
    """After folder rules or project folders change: re-derive groups and labels (job ``index.refresh_meta``)."""
    jobs.enqueue(s, kind="index.refresh_meta", payload={"source_id": str(source_id) if source_id else None},
                 actor_id=actor_id, dedupe_key=str(source_id) if source_id else jobs.ALL)


@jobs.handler("index.refresh_meta")
def refresh_meta(ctx: JobContext) -> dict:
    sid = ctx.payload.get("source_id")
    n = 0
    with session_scope() as s:
        q = select(Source)
        if sid:
            q = q.where(Source.id == uuid.UUID(sid))
        for src in s.scalars(q):
            meta = SourceMeta(s, src)
            ids = []
            for d in s.scalars(select(Document).where(Document.source_id == src.id)):
                g = meta.groups(d.rel_path)
                if sorted(d.groups) != g:
                    d.groups = g
                ids.append(d.id)
            s.flush()
            for i in range(0, len(ids), 200):
                n += push_documents(s, ids[i:i + 200])
    return {"documents": n}


@jobs.handler("index.rebuild")
def rebuild(ctx: JobContext) -> dict:
    joblog.step("Suchindex leeren")
    get_index().clear()
    joblog.step("Dateien neu eintragen")
    n = 0
    with session_scope() as s:
        ids = list(s.scalars(select(Document.id).where(Document.status.in_((DOC_INDEXED, DOC_ERROR)))))
        for i in range(0, len(ids), 200):
            joblog.progress(i, len(ids))
            n += push_documents(s, ids[i:i + 200])
    joblog.step("Normenregister eintragen")
    reindex_norms()
    return {"documents": n}


# --- norms --------------------------------------------------------------------------------------------------------

def norm_index_doc(n: Norm) -> IndexDoc:
    sections = " ".join(f"{x.get('ziffer', '')} {x.get('titel', '')} {x.get('notiz', '')}" for x in n.sections or [])
    content = "\n".join(filter(None, [" ".join(n.topics or []), " ".join(n.keywords or []), sections,
                                      n.office_note or ""]))
    return IndexDoc(key=f"norm:{n.id}", kind="norm", doc_id=str(n.id), title=f"{n.code} {n.title}", name=n.code,
                    path=n.edition, content=content, groups=["*"], mtime=n.updated_at or datetime.now(UTC),
                    ext="norm", source=n.publisher)


def norm_text_docs(s: Session, n: Norm) -> list[IndexDoc]:
    """One index entry per page of the entry's full text ("Volltext im Index"), so a hit names its page.
    Text from a file on the NAS (a linked file, or each file of a linked folder) is visible only to that file's NAS
    groups; text from a public link or an uploaded copy to everyone in the office."""
    if not (n.text_indexed and n.text_status == "geladen"):
        return []
    pages = list(s.scalars(select(NormPage).where(NormPage.norm_id == n.id).order_by(NormPage.page_no)))
    doc_ids = {p.document_id for p in pages if p.document_id}
    groups = dict(s.execute(select(Document.id, Document.groups).where(Document.id.in_(doc_ids))).all()) if doc_ids \
        else {}
    # A page from a NAS file carries that file's groups; a public text or an uploaded copy is for the whole office.
    return [IndexDoc(key=f"norm:{n.id}:{p.page_no}", kind="norm", doc_id=str(n.id), title=f"{n.code} {n.title}",
                     name=n.code, path=n.edition, content=p.text, page=p.page_no, page_label=p.label,
                     groups=list(groups.get(p.document_id) or []) if p.document_id else ["*"],
                     mtime=n.text_loaded_at or n.updated_at or datetime.now(UTC), ext="norm", source=n.publisher)
            for p in pages]


def reindex_norms() -> int:
    with session_scope() as s:
        norms = list(s.scalars(select(Norm)))
        idx = get_index()
        idx.delete_kind("norm")
        idx.replace_many({str(n.id): [norm_index_doc(n), *norm_text_docs(s, n)] for n in norms})
    return len(norms)


@jobs.handler("norms.reindex")
def norms_reindex(ctx: JobContext) -> dict:
    return {"norms": reindex_norms()}
