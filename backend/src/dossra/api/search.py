"""Search, documents and the start page."""

from __future__ import annotations

import asyncio
import mimetypes
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.access import may_see
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Alert, Document, DocumentPage, Norm, Project, Source, Tag
from ..extract import SUPPORTED
from ..geodata import service as geodata
from ..modules import ai_settings, duplicates, exclusions, features, site, tags
from ..modules import projects as proj
from ..providers.runtime import instance
from ..providers.sdk import ProviderError
from ..search.index import get_index
from ..search.question import as_query, is_question, search_words
from ..search.service import Searcher
from .deps import DB, principal

router = APIRouter(prefix="/api", tags=["search"])

MAX_DOCS = 1000  # the most files one search groups (Searcher MAX_PAGE_HITS)


def _visible_doc(s: Session, p: Principal, doc_id: uuid.UUID) -> Document:
    d = s.get(Document, doc_id)
    # Not visible -> 404, never 403: do not reveal that a file exists (Vigildex rule).
    if d is None or not may_see(p.nas_groups, d.groups):
        raise HTTPException(404, "Nicht gefunden.")
    return d


def files_with_tags(s: Session, tag_ids: list[uuid.UUID] | None) -> list[str] | None:
    """The tag filter as file ids for the Searcher; None without the filter."""
    if not tag_ids:
        return None
    chosen = [s.get(Tag, x) for x in tag_ids]
    if None in chosen:
        raise HTTPException(404, "Diesen Tag gibt es nicht mehr.")
    return tags.document_ids(s, chosen)


@router.get("/search")
def search(q: str = Query("", max_length=500), projekt: list[uuid.UUID] | None = Query(None),
           typ: list[str] | None = Query(None),
           quelle: list[uuid.UUID] | None = Query(None), jahr: str | None = Query(None, max_length=9),
           tag: list[uuid.UUID] | None = Query(None),
           ordner: str | None = Query(None, max_length=2000), unterordner: bool = True,
           offset: int = Query(0, ge=0, le=10_000), limit: int = Query(20, ge=1, le=1000),
           sort: str = Query("relevanz", pattern="^(relevanz|neu)$"),
           ausschluss: str = Query("an", pattern="^(an|aus)$"), kopien: bool = False,
           s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """`tag`: files with any of these tags or a tag below one of them. `ausschluss=aus` shows the
    files that search exclusion rules (System › Ausschlüsse) would hide. Files with identical content are one hit, the
    oldest of those that match, with the others in `copies`; `kopien=true` gives every file its own hit.
    A question ("Welcher Abbrand gilt nach TEST 901?") is searched by its words: all of them, or if no file has them
    all, any of them. The answer then has `question` true and the words in `question_words`."""
    question = is_question(q)
    asked = search_words(q) if question else []
    text = as_query(asked) if asked else q
    numbers = None
    scope = None
    if projekt:
        chosen = [proj.get_visible(s, p, x) for x in projekt]
        if None in chosen:
            raise HTTPException(404, "Projekt nicht gefunden.")
        numbers = [x.number.lower() for x in chosen]
        if len(chosen) == 1:
            scope = {"id": str(chosen[0].id), "number": chosen[0].number, "name": chosen[0].name}
    searcher = Searcher(get_index(), lambda t: proj.resolve_numbers(s, p, t),
                        lambda f, v: site.resolve_field(s, p, f, v), lambda t: tags.resolve(s, t),
                        None if kopien else lambda ids: duplicates.copies_of(s, p, ids))
    tagged = files_with_tags(s, tag)
    rules = exclusions.rules(s) if ausschluss == "an" else []

    def run(off: int, lim: int):
        return searcher.search(text, groups=list(p.nas_groups), project_numbers=numbers,
                               hidden_projects=proj.hidden_numbers(s, p), ext=typ, sources=[str(x) for x in quelle or []],
                               year=jahr, offset=off, limit=lim, newest_first=sort == "neu",
                               exclude=rules, folder=ordner, subfolders=unterordner, only_docs=tagged,
                               with_choices=off == 0 and lim < MAX_DOCS)

    def in_db(hit_ids: list[str]) -> dict[uuid.UUID, Document]:
        ids = [uuid.UUID(i) for i in hit_ids]
        return {d.id: d for d in s.scalars(select(Document).where(Document.id.in_(ids)))} if ids else {}

    r = run(offset, limit)
    if len(asked) > 1 and not r.total_documents and not r.norms:
        text = as_query(asked, any_word=True)
        r = run(offset, limit)
    docs = in_db([h.doc_id for h in r.hits])
    if any(uuid.UUID(h.doc_id) not in docs for h in r.hits):
        # Files in the index that are no longer in the database (deleted, or the database was reset while the
        # index stayed): remove all of them that match, then search again, so this page and the counts are right.
        everything = run(0, MAX_DOCS)
        known = in_db([h.doc_id for h in everything.hits])
        index = get_index()
        for h in everything.hits:
            if uuid.UUID(h.doc_id) not in known:
                index.delete_document(h.doc_id)
        r = run(offset, limit)
        docs = in_db([h.doc_id for h in r.hits])
    copies = in_db([c for h in r.hits for c in h.copies])
    sources = {x.id: x.name for x in s.scalars(select(Source))}
    projects = {x.number.lower(): x for x in s.scalars(proj.visible_query(p))}
    hits = []
    for h in r.hits:
        d = docs.get(uuid.UUID(h.doc_id))
        if d is None:
            continue
        if not may_see(p.nas_groups, d.groups):  # index and database disagree: trust the database
            continue
        pr = next((projects[n] for n in h.projects if n in projects), None)
        hits.append({
            "id": h.doc_id, "name": d.name, "title": d.title, "ext": d.ext, "path": d.rel_path,
            "folder": d.rel_path.rsplit("/", 1)[0] if "/" in d.rel_path else "", "source": sources.get(d.source_id),
            "source_id": str(d.source_id),
            "open_url": d.open_url, "snippet": h.snippet, "page": h.page_label or None, "pages": h.pages,
            "modified": d.mtime.isoformat(), "size": d.size, "ocr": d.ocr_used,
            "text_searched": h.has_text, "text_note": None if h.has_text else _text_note(d), "score": h.score,
            "places": h.places, "words_found": h.words_found, "words": h.words,
            "project": {"id": str(pr.id), "number": pr.number, "name": pr.name, "phase": pr.phase} if pr else None,
            "copies": [{"id": str(c.id), "name": c.name, "path": c.rel_path, "source": sources.get(c.source_id)}
                       for c in (copies.get(uuid.UUID(i)) for i in h.copies) if c],
        })
    # System › Funktionen: with "Normen und Gesetze" switched off, search shows files only (the register stays).
    norm_ids = [uuid.UUID(n.doc_id) for n in r.norms] if features.area_on(s, "norms") else []
    norms = []
    if norm_ids:
        by_id = {n.id: n for n in s.scalars(select(Norm).where(Norm.id.in_(norm_ids)))}
        found = {uuid.UUID(n.doc_id): n for n in r.norms}
        # page and snippet only when the hit is in the entry's full text ("Volltext im Index"), so it can be cited.
        norms = [{**_norm_card(by_id[i]), "score": found[i].score, "page": found[i].page_label or None,
                  "snippet": found[i].snippet if found[i].page else None} for i in norm_ids if i in by_id]
    return {"query": q, "documents": r.total_documents, "pages": r.total_pages, "took_ms": r.took_ms, "error": r.error,
            "hits": hits, "norms": norms, "scope": scope, "offset": offset, "limit": limit, "ext_counts": r.ext_counts,
            "projects": _project_cards(projects, r.project_counts), "hidden": r.hidden, "hidden_by": r.hidden_by,
            "choices": _choices(sources, projects, r.choices) if r.choices else None,
            "question": question, "question_words": asked, "ai": ai_settings.available(s)}


def _choices(sources: dict, projects: dict, found: dict[str, dict[str, int | None]]) -> dict:
    """The counts in the filter menus for this search: file endings, sources and visible projects with matching files.
    `hits` is the number of files, or None when there are too many to count."""
    return {
        "ext": found["ext"],
        "sources": [{"id": str(i), "name": n, "hits": found["source"][str(i)]}
                    for i, n in sorted(sources.items(), key=lambda x: x[1].lower()) if str(i) in found["source"]],
        "projects": [{"id": str(x.id), "number": x.number, "name": x.name, "status": x.status, "hits": found["project"][n]}
                     for n, x in sorted(projects.items(), key=lambda i: i[1].number, reverse=True) if n in found["project"]],
    }


def _project_cards(projects: dict, counts: dict[str, int]) -> list[dict]:
    """Visible projects with matching files, most matches first: the project cards among the results."""
    cards = [{"id": str(x.id), "number": x.number, "name": x.name, "phase": x.phase, "hits": counts[n]}
             for n, x in projects.items() if counts.get(n)]
    return sorted(cards, key=lambda c: -c["hits"])


def _text_note(d: Document) -> str:
    """Why a file was found only by name or folder, for the result line."""
    if d.ext not in SUPPORTED:  # by file type, also for files read before this note was stored
        return "Nur Dateiname und Ordner durchsuchbar"
    if d.status in ("pending", "processing"):
        return "Wird noch gelesen"
    return d.error or "Kein Text in der Datei"


def _norm_card(n: Norm) -> dict:
    return {"id": str(n.id), "code": n.code, "edition": n.edition, "title": n.title, "publisher": n.publisher,
            "status": n.status, "viewer_url": n.viewer_url, "office_note": n.office_note, "sections": n.sections,
            "verified": n.verified}


@router.get("/documents/{doc_id}")
def document(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    d = _visible_doc(s, p, doc_id)
    pages = s.execute(select(DocumentPage.page_no, DocumentPage.label, func.length(DocumentPage.text))
                      .where(DocumentPage.document_id == d.id).order_by(DocumentPage.page_no)).all()
    src = s.get(Source, d.source_id)
    return {"id": str(d.id), "name": d.name, "title": d.title, "path": d.rel_path, "ext": d.ext, "size": d.size,
            "source": {"id": str(d.source_id), "name": src.name if src else None},
            "modified": d.mtime.isoformat(), "status": d.status, "note": d.error, "ocr": d.ocr_used,
            "open_url": d.open_url, "pages": [{"no": n, "label": lbl, "chars": c} for n, lbl, c in pages]}


@router.get("/documents/{doc_id}/pages/{page_no}")
def document_page(doc_id: uuid.UUID, page_no: int, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    _visible_doc(s, p, doc_id)
    pg = s.get(DocumentPage, (doc_id, page_no))
    if pg is None:
        raise HTTPException(404, "Seite nicht gefunden.")
    return {"no": pg.page_no, "label": pg.label, "text": pg.text}


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> Response:
    """The file itself, read through the source with Dossra's read-only account (for people not on the NAS)."""
    d = _visible_doc(s, p, doc_id)
    src = s.get(Source, d.source_id)
    try:
        data = asyncio.run(instance(src).read_file(d.ref, get_settings().extract_max_mb * 1024 * 1024))
    except ProviderError as exc:
        raise HTTPException(502, f"Datei nicht lesbar: {exc}") from exc
    mime = mimetypes.guess_type(d.name)[0] or "application/octet-stream"
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(d.name)}", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox"})


@router.get("/search/options")
def search_options(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Choices for the filter dropdowns on the search page: projects, sources, file endings and years this person can
    see. A source, ending or year shows only if the person can see at least one file with it, so the list hides nothing
    new. Endings Dossra knows by name only (.dwg, .bak ...) are left out: their content is not in the index.
    Projects are all listed, for other menus too; `files` says if the index has files of it."""
    index = Searcher(get_index(), lambda t: proj.resolve_numbers(s, p, t)).in_index(
        groups=list(p.nas_groups), hidden_projects=proj.hidden_numbers(s, p), exclude=exclusions.rules(s))
    visible = Document.groups.overlap(list(p.nas_groups) + ["*"])
    projects = s.scalars(proj.visible_query(p).order_by(Project.status != "aktiv", Project.number.desc()))
    sources = s.execute(select(Source.id, Source.name).where(select(Document.id).where(
        Document.source_id == Source.id, visible).exists()).order_by(Source.name)).all()
    year = func.extract("year", Document.mtime)
    years = s.scalars(select(year).where(visible).group_by(year).order_by(year.desc())).all()
    return {
        "projects": [{"id": str(x.id), "number": x.number, "name": x.name, "status": x.status,
                      "files": x.number.lower() in index["project"]} for x in projects],
        "ext": sorted(index["ext"] & SUPPORTED),
        "sources": [{"id": str(i), "name": n} for i, n in sources],
        "years": [int(y) for y in years],
        "tags": tags.listing(s, p),
        # "Art" filter: public data parts with their own search that are on (geodata, board "Idee 17").
        "kinds": [{"key": x.key, "name": x.name} for x in geodata.searchable_parts(s)],
    }


@router.get("/overview")
def overview(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Start page and status bar: counts, open alerts, recent projects."""
    counts = dict(s.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    last_sync = s.scalar(select(func.max(Source.last_sync_at)))
    alerts = s.scalars(select(Alert).where(Alert.resolved_at.is_(None)).order_by(Alert.created_at.desc()).limit(5))
    recent = s.scalars(proj.visible_query(p).where(Project.status == "aktiv").order_by(Project.number.desc()).limit(6))
    return {
        "office": get_settings().office_name,
        "files": sum(counts.values()), "indexed": counts.get("indexed", 0),
        "pending": counts.get("pending", 0) + counts.get("processing", 0) + counts.get("meta", 0),
        "errors": counts.get("error", 0), "last_sync": last_sync.isoformat() if last_sync else None,
        "sources": s.scalar(select(func.count()).select_from(Source)) or 0,
        # Header "NAS verbunden": switched-on sources whose last sync or check failed.
        "source_problems": s.scalar(select(func.count()).select_from(Source).where(
            Source.enabled.is_(True), Source.last_status.startswith("Fehler"))) or 0,
        "alerts": [{"id": str(a.id), "title": a.title, "kind": a.kind, "created": a.created_at.isoformat()} for a in alerts],
        "projects": [{"id": str(x.id), "number": x.number, "name": x.name, "phase": x.phase} for x in recent],
    }
