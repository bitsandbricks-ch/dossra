"""Admin API for System › Übersicht, "Was liegt auf meinem NAS?" (/admin, board "Idee 13").

Everything here comes from the index (the ``document`` and ``document_page`` tables). Dossra does not ask the NAS
again, so the page is fast and works while the NAS is busy. Because of that it shows what Dossra has found, not
the free space on the disks.

Permissions: a person sees only the files their NAS groups allow, like everywhere else. Files they can't see are
not counted anywhere on the page, so two admins with different groups can see different totals.

Dates: "Neu pro Jahr", "letzte 30 Tage" and "lange unverändert" use the file's modification time on the NAS, the
only date every file has. A photo copied to the NAS keeps the date it was taken or last edited.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Integer, String, case, cast, func, select
from sqlalchemy.orm import Session

from ..core.access import EVERYONE
from ..core.auth import Principal
from ..core.models import DOC_ERROR, DOC_INDEXED, NO_HASH, Document, DocumentPage, Source
from .deps import DB, admin

router = APIRouter(prefix="/api/admin", tags=["admin"])

# File types, largest group first in the mock. "Andere" takes everything else. To add an ending, add it here;
# the page and the search link follow.
KINDS: list[tuple[str, str, tuple[str, ...]]] = [
    ("fotos", "Fotos", ("jpg", "jpeg", "png", "heic", "heif", "tif", "tiff", "gif", "webp", "bmp",
                        "cr2", "cr3", "arw", "nef", "dng", "raf", "orf", "rw2")),
    ("videos", "Videos", ("mp4", "mov", "m4v", "avi", "mkv", "mts", "wmv", "mpg", "mpeg", "webm")),
    ("archive", "Archive (zip)", ("zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz", "dmg", "iso")),
    ("dokumente", "Dokumente", ("pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp", "rtf",
                                "txt", "md", "csv", "pages", "numbers", "key", "msg", "eml", "indd", "idml")),
    ("musik", "Musik", ("mp3", "flac", "wav", "m4a", "aac", "ogg", "aif", "aiff")),
    ("plaene", "Pläne und 3D", ("dwg", "dxf", "dwf", "ifc", "pln", "pla", "skp", "3dm", "rvt", "rfa", "plt", "obj",
                                "fbx", "stl", "3ds", "max", "blend", "c4d")),
]
OTHER = ("andere", "Andere")
KIND_OF = {ext: key for key, _, exts in KINDS for ext in exts}
PHOTOS = KINDS[0][2]

YEARS = 15  # bars in "Neu pro Jahr"; older files count in the first bar
TOP_FORMATS = 9
RECENT_DAYS = 30
UNCHANGED_YEARS = 3


def _filters(p: Principal, source: uuid.UUID | None) -> list:
    out = [Document.groups.overlap(list(p.nas_groups) + [EVERYONE])]
    if source:
        out.append(Document.source_id == source)
    return out


def kind_of(ext: str) -> str:
    return KIND_OF.get(ext.lower(), OTHER[0])


def _by_ext(s: Session, where: list) -> dict[str, tuple[int, int]]:
    """ext -> (files, bytes)."""
    ext = func.lower(Document.ext)
    rows = s.execute(select(ext, func.count(), func.coalesce(func.sum(Document.size), 0))
                     .where(*where).group_by(ext)).all()
    return {e or "": (int(n), int(b)) for e, n, b in rows}


def _kinds(by_ext: dict[str, tuple[int, int]]) -> list[dict]:
    sums = {key: [0, 0] for key, _, _ in KINDS} | {OTHER[0]: [0, 0]}
    for ext, (n, b) in by_ext.items():
        k = sums[kind_of(ext)]
        k[0] += n
        k[1] += b
    out = [{"key": key, "label": label, "ext": list(exts), "files": sums[key][0], "bytes": sums[key][1]}
           for key, label, exts in KINDS]
    out.append({"key": OTHER[0], "label": OTHER[1], "ext": [], "files": sums[OTHER[0]][0],
                "bytes": sums[OTHER[0]][1]})
    return out


def _folder_of():
    """The folder a file is in (its path without the name), for counting folders."""
    return case((func.strpos(Document.rel_path, "/") > 0,
                 func.regexp_replace(Document.rel_path, "/[^/]*$", "")), else_="")


def overview(s: Session, p: Principal, source: uuid.UUID | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    where = _filters(p, source)

    total = s.execute(select(func.count(), func.coalesce(func.sum(Document.size), 0),
                             func.count(func.distinct(cast(Document.source_id, String) + ":" + _folder_of())),
                             func.count(func.distinct(Document.source_id)))
                      .where(*where)).one()
    files, size, folders, sources = (int(x) for x in total)
    status = dict(s.execute(select(Document.status, func.count()).where(*where).group_by(Document.status)).all())
    indexed = int(status.get(DOC_INDEXED, 0)) + int(status.get(DOC_ERROR, 0))
    pending = files - indexed  # pending, meta, processing

    by_ext = _by_ext(s, where)
    since = now - timedelta(days=RECENT_DAYS)
    recent_ext = _by_ext(s, [*where, Document.mtime >= since])
    recent = _kinds(recent_ext)
    recent_bytes = sum(k["bytes"] for k in recent)
    recent_top = max(recent, key=lambda k: k["bytes"]) if recent_bytes else None

    formats = sorted(((e, n, b) for e, (n, b) in by_ext.items() if e), key=lambda x: (-x[2], -x[1], x[0]))

    year = cast(func.extract("year", func.timezone("Europe/Zurich", Document.mtime)), Integer)
    per_year = s.execute(select(year, func.count(), func.coalesce(func.sum(Document.size), 0))
                         .where(*where).group_by(year)).all()
    first_year = now.year - YEARS + 1
    years = {y: {"year": y, "files": 0, "bytes": 0, "older": False} for y in range(first_year, now.year + 1)}
    for y, n, b in per_year:
        bar = years.get(max(int(y), first_year))
        if bar is None:  # a date in the future: wrong clock on a camera
            continue
        bar["files"] += int(n)
        bar["bytes"] += int(b)
        bar["older"] = bar["older"] or int(y) < first_year

    oldest = s.execute(select(Document.id, Document.name, Document.mtime).where(*where)
                       .order_by(Document.mtime, Document.name).limit(1)).first()
    photos = s.scalar(select(func.count()).where(*where, func.lower(Document.ext).in_(PHOTOS))) or 0
    located = s.scalar(select(func.count(func.distinct(Document.id)))
                       .join(DocumentPage, DocumentPage.document_id == Document.id)
                       .where(*where, func.lower(Document.ext).in_(PHOTOS), DocumentPage.text.like("%GPS: %"))) or 0
    pages, ocr_pages = s.execute(select(func.coalesce(func.sum(Document.page_count), 0),
                                        func.coalesce(func.sum(case((Document.ocr_used, Document.page_count),
                                                                    else_=0)), 0))
                                 .where(*where, Document.status == DOC_INDEXED)).one()
    dup = (select(Document.sha256, (func.count() - 1) * func.max(Document.size)).where(
        *where, Document.sha256.is_not(None), Document.sha256 != NO_HASH, Document.size > 0)
        .group_by(Document.sha256).having(func.count() > 1).subquery())
    wasted = s.scalar(select(func.coalesce(func.sum(dup.c[1]), 0))) or 0
    errors = int(status.get(DOC_ERROR, 0))
    cutoff = now.replace(year=now.year - UNCHANGED_YEARS) if not (now.month == 2 and now.day == 29) \
        else now - timedelta(days=365 * UNCHANGED_YEARS)
    unchanged = s.execute(select(func.count(), func.coalesce(func.sum(Document.size), 0))
                          .where(*where, Document.mtime < cutoff)).one()

    return {
        "totals": {"bytes": size, "files": files, "folders": folders, "sources": sources,
                   "indexed": indexed, "pending": pending, "share_indexed": indexed / files if files else 0,
                   "recent_bytes": recent_bytes, "recent_files": sum(k["files"] for k in recent),
                   "recent_kind": recent_top["label"] if recent_top else None, "recent_days": RECENT_DAYS},
        "kinds": _kinds(by_ext),
        "formats": [{"ext": e, "files": n, "bytes": b} for e, n, b in formats[:TOP_FORMATS]],
        "years": list(years.values()),
        "facts": {
            "oldest": {"id": str(oldest.id), "name": oldest.name, "modified": oldest.mtime.isoformat()}
            if oldest else None,
            "photos": int(photos), "photos_located": int(located),
            "pages": int(pages), "ocr_pages": int(ocr_pages),
            "duplicate_bytes": int(wasted),
            "unreadable": errors,
            "unchanged_bytes": int(unchanged[1]), "unchanged_files": int(unchanged[0]),
            "unchanged_years": UNCHANGED_YEARS,
        },
    }


TREE_FOLDERS = 50  # folders shown per level
TREE_FILES = 10  # biggest files shown per level; the rest is one "N weitere Dateien" line


def tree(s: Session, p: Principal, source: uuid.UUID | None, path: str) -> dict:
    """One level of the folder tree ("Grösste Ordner und Dateien"): the subfolders of ``path`` with their size and
    file count, and its biggest files, largest first. Without a source and with several sources the level is the
    list of sources. Only files the viewer's NAS groups allow count."""
    where = _filters(p, None)
    if source is None:
        rows = s.execute(select(Source.id, Source.name, func.count(), func.coalesce(func.sum(Document.size), 0))
                         .join(Source, Source.id == Document.source_id).where(*where)
                         .group_by(Source.id, Source.name).order_by(func.sum(Document.size).desc())).all()
        if len(rows) != 1:
            total = sum(int(r[3]) for r in rows)
            return {"source": None, "path": "", "bytes": total, "files": sum(int(r[2]) for r in rows),
                    "folders": [{"source": str(i), "path": "", "name": n, "files": int(c), "bytes": int(b)}
                                for i, n, c, b in rows], "files_list": [], "more_files": 0, "more_bytes": 0}
        source = rows[0][0]
    path = path.strip("/")
    where = [*where, Document.source_id == source]
    if path:
        where.append(func.starts_with(Document.rel_path, path + "/"))
    rest = func.substr(Document.rel_path, len(path) + 2) if path else Document.rel_path
    is_file = func.strpos(rest, "/") == 0
    child = func.split_part(rest, "/", 1)
    total = s.execute(select(func.count(), func.coalesce(func.sum(Document.size), 0)).where(*where)).one()
    folders = s.execute(select(child, func.count(), func.coalesce(func.sum(Document.size), 0))
                        .where(*where, ~is_file).group_by(child)
                        .order_by(func.sum(Document.size).desc(), child).limit(TREE_FOLDERS)).all()
    files = s.execute(select(Document.id, Document.name, Document.ext, Document.size, Document.mtime)
                      .where(*where, is_file).order_by(Document.size.desc(), Document.name).limit(TREE_FILES)).all()
    all_files = s.execute(select(func.count(), func.coalesce(func.sum(Document.size), 0)).where(*where, is_file)).one()
    prefix = path + "/" if path else ""
    return {
        "source": str(source), "path": path, "files": int(total[0]), "bytes": int(total[1]),
        "folders": [{"source": str(source), "path": prefix + name, "name": name, "files": int(n), "bytes": int(b)}
                    for name, n, b in folders],
        "files_list": [{"id": str(i), "name": n, "ext": e, "bytes": int(b), "modified": m.isoformat()}
                       for i, n, e, b, m in files],
        "more_files": int(all_files[0]) - len(files),
        "more_bytes": int(all_files[1]) - sum(int(f[3]) for f in files),
    }


@router.get("/overview/tree")
def get_tree(quelle: uuid.UUID | None = Query(None), pfad: str = Query("", max_length=2000), s: Session = DB,
             p: Principal = Depends(admin)) -> dict:
    return tree(s, p, quelle, pfad)


@router.get("/overview")
def get_overview(quelle: uuid.UUID | None = Query(None), s: Session = DB, p: Principal = Depends(admin)) -> dict:
    data = overview(s, p, quelle)
    # The source menu lists every source with a file this person can see.
    visible = select(Document.source_id).where(*_filters(p, None)).distinct()
    data["sources"] = [{"id": str(i), "name": n} for i, n in
                       s.execute(select(Source.id, Source.name).where(Source.id.in_(visible)).order_by(Source.name))]
    return data
