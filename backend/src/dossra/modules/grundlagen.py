"""Grundlagen: norms, laws, the office's own rules and contracts in one list (board "Idee 14", docs/grundlagen.md).

Every entry is a row of the norm register (core.models.Norm) with a pack. This module holds the rules that belong to
the Grundlagen view:

- which pack an entry falls into when nobody chose one (by its number),
- full text: an entry can keep its text in the index ("Volltext im Index"), loaded from its public link or the
  office's own file (job ``grundlagen.load_text``); switching it off deletes the text and keeps the link,
- paid standards (SIA, SN, EN, ISO, DIN): full text only from the office's own copy, and only while the office
  setting allows it (Mike 2026-12-21: allowed); switched off, they are register-only again,
- "Zitiert in": how many of *your* files mention the entry's number (search index, NAS permissions applied),
- the short note under the title: an open alert, or a contract deadline coming up,
- deadline alerts for contracts (daily job ``grundlagen.check_deadlines``).
"""

from __future__ import annotations

import html
import logging
import re
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core import jobs
from ..core.config import get_settings as app_settings
from ..core.db import session_scope
from ..core.jobs import JobContext, PermanentJobError
from ..core.models import NORM_PACKS, AppSetting, Document, DocumentPage, Norm, NormPage
from ..extract import ExtractError, extract
from ..search.index import get_index
from ..search.service import Searcher
from . import norms as nm

PACK_LABELS = {
    "bau_ch": "Bau CH",
    "recht_ch": "Recht CH",
    "technik": "Technik",
    "eu_recht": "Recht EU",
    "audit": "Audit und Managementsysteme",
    "it": "IT und Informationssicherheit",
    "eigene": "Eigene Vorgaben",
    "vertraege": "Verträge und Fristen",
}
assert set(PACK_LABELS) == set(NORM_PACKS)

# Standards you pay for (SIA, SN, EN, ISO, DIN, VSS). Their full text may only come from the office's own copy, and
# only while the office setting "paid_full_text" is on (docs/grundlagen.md). The publisher's viewer link is fine.
PAID_PREFIXES = ("SIA", "SN", "EN", "ISO", "DIN", "VSS")
PAID_PUBLISHERS = {"SIA", "SNV", "SN", "ISO", "DIN", "CEN", "VSS"}

SETTINGS_KEY = "grundlagen"
# Mike 2026-12-21: "if nothing is specified assume that it is allowed (for everything) sia as well".
DEFAULT_SETTINGS = {"paid_full_text": True}

# How long before a contract deadline the reminder comes, and how far ahead the list shows it.
REMIND_DAYS = 30
SHOW_DEADLINE_DAYS = 180


def is_paid(code: str, publisher: str | None) -> bool:
    first = re.split(r"[\s\-/]", (code or "").strip(), maxsplit=1)[0].upper()
    return first in PAID_PREFIXES or (publisher or "").strip().upper() in PAID_PUBLISHERS


def default_pack(code: str, publisher: str | None = None) -> str:
    """The pack for an entry nobody sorted: SN/EN/ISO/DIN -> Technik, SR -> Recht CH, EU -> Recht EU, else Bau CH."""
    first = re.split(r"[\s\-/]", (code or "").strip(), maxsplit=1)[0].upper()
    if first in ("SN", "EN", "ISO", "DIN"):
        return "technik"
    if first == "SR" or (publisher or "").lower() in ("fedlex", "bund"):
        return "recht_ch"
    if first in ("EU", "EG", "EWG") or (publisher or "").lower() in ("eu", "eur-lex"):
        return "eu_recht"
    return "bau_ch"


def text_mode(n: Norm) -> str:
    """'index' when the full text is in Dossra's index, 'volltext' when it can be opened (public link or office
    file), else 'register'."""
    if n.text_indexed and n.text_status == "geladen":
        return "index"
    return "volltext" if (n.full_text_url or n.file_path or n.upload_name) else "register"


def get_settings(s: Session) -> dict:
    row = s.get(AppSetting, SETTINGS_KEY)
    return {k: bool((row.value if row else {}).get(k, v)) for k, v in DEFAULT_SETTINGS.items()}


def save_settings(s: Session, *, paid_full_text: bool, actor_id=None) -> dict:
    """Switching paid full text off takes the text of every paid standard out of the index (links stay)."""
    row = s.get(AppSetting, SETTINGS_KEY)
    if row is None:
        row = AppSetting(key=SETTINGS_KEY, value={})
        s.add(row)
    row.value = {**(row.value or {}), "paid_full_text": bool(paid_full_text)}
    row.updated_by = actor_id
    s.flush()
    if not paid_full_text:
        for n in s.scalars(select(Norm).where(Norm.text_indexed.is_(True))):
            if is_paid(n.code, n.publisher):
                drop_text(s, n)
        jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    return get_settings(s)


def check_full_text(code: str, publisher: str | None, full_text_url: str | None, file_path: str | None,
                    text_indexed: bool = False, paid_allowed: bool = True, uploaded: bool = False) -> str | None:
    """The error text when an entry's full text is not allowed, else None. `uploaded`: the office's own PDF is
    stored in Dossra (counts as the office's own copy, like `file_path`)."""
    if not is_paid(code, publisher):
        return None
    if not paid_allowed and (full_text_url or file_path or text_indexed or uploaded):
        return (f"{code} ist eine bezahlte Norm und das Büro führt bezahlte Normen nur als Register (Nummer, "
                "Ausgabe, Status). Kein Volltext-Link, keine Datei.")
    if text_indexed and not (file_path or uploaded):
        return (f"{code} ist eine bezahlte Norm: den Volltext liest Dossra nur aus der eigenen Kopie des Büros. "
                "Bitte das PDF hochladen oder «Datei im Büroarchiv» angeben.")
    return None


def default_licence_note(n: Norm, today: date | None = None) -> str:
    """What the office can say about the text's source and terms, for an entry switched to full text."""
    day = (today or date.today()).strftime("%d.%m.%Y")
    if n.upload_name:
        own = "Lizenz des Büros. " if is_paid(n.code, n.publisher) else ""
        return (f"Eigene Kopie des Büros, in Dossra hochgeladen ({n.upload_name}). {own}Datei und Text bleiben im "
                f"Büro. Volltext eingeschaltet am {day}.")
    if n.file_path:
        if is_paid(n.code, n.publisher):
            return (f"Eigene Kopie des Büros ({n.file_path}), Lizenz des Büros. Text bleibt im Büro. "
                    f"Volltext eingeschaltet am {day}.")
        return f"Datei im Büroarchiv ({n.file_path}). Volltext eingeschaltet am {day}."
    host = (urlparse(n.full_text_url or "").hostname or "").removeprefix("www.")
    if (n.publisher or "").upper() == "VKF":
        return ("© VKF. Frei lesbar auf bsvonline.ch, von der IOTH verbindlich erklärt. Keine Lizenz zur "
                f"Weiterverwendung angegeben (geprüft 21.12.2026). Volltext eingeschaltet am {day}; bei Einwand der "
                "VKF auf «nur Link» zurückstellen.")
    return f"Öffentlich zugänglich auf {host}. Quelle: {n.full_text_url}. Volltext eingeschaltet am {day}."


# --- full text ------------------------------------------------------------------------------------------------------

log = logging.getLogger("dossra.grundlagen")
USER_AGENT = "Dossra/0.1 (Grundlagen)"
MAX_DOWNLOAD = 80_000_000


# One page of text: its label ("S. 4", "SIA 265.pdf, S. 4"), the text, and the NAS file it came from (or None).
TextPage = tuple[str, str, uuid.UUID | None]


class LoadError(Exception):
    """The text cannot be loaded. German, shown next to the entry."""


def _download(url: str, client: httpx.Client | None = None) -> tuple[bytes, str]:
    own = client is None
    client = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    try:
        r = client.get(url)
    except httpx.HTTPError as exc:
        raise LoadError(f"Link nicht erreichbar ({type(exc).__name__})") from exc
    finally:
        if own:
            client.close()
    if r.status_code != 200:
        raise LoadError(f"Link antwortet mit HTTP {r.status_code}")
    if len(r.content) > MAX_DOWNLOAD:
        raise LoadError("Datei hinter dem Link ist zu gross")
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    path = urlparse(url).path.lower()
    if ctype == "application/pdf" or r.content[:5] == b"%PDF-" or path.endswith(".pdf"):
        return r.content, "pdf"
    if "html" in ctype or path.endswith((".html", ".htm")):
        return r.content, "html"
    ext = PurePosixPath(path).suffix.lstrip(".")
    return r.content, ext or "txt"


MAX_UPLOAD = 150_000_000


def upload_path(norm_id) -> Path:
    """Where the office's own uploaded copy is kept: in the data folder, next to the index, never sent anywhere."""
    return app_settings().data_dir / "grundlagen" / f"{norm_id}.pdf"


def has_upload(n: Norm) -> bool:
    return bool(n.upload_name) and upload_path(n.id).is_file()


def save_upload(s: Session, n: Norm, data: bytes, name: str) -> None:
    """Keep the office's PDF for this entry and load its text ("Volltext im Index" goes on). Raises ValueError."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("Bitte ein PDF hochladen.")
    if len(data) > MAX_UPLOAD:
        raise ValueError("Das PDF ist zu gross (höchstens 150 MB).")
    err = check_full_text(n.code, n.publisher, n.full_text_url, n.file_path, True, get_settings(s)["paid_full_text"],
                          uploaded=True)
    if err:
        raise ValueError(err)
    path = upload_path(n.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    n.upload_name = (PurePosixPath(name.replace("\\", "/")).name or "Kopie.pdf")[:300]
    n.text_indexed = True
    n.licence_note = default_licence_note(n)
    request_text(s, n)


def remove_upload(s: Session, n: Norm) -> None:
    """Delete the uploaded copy. The text then comes from the NAS file or the link, if there is one, else it goes."""
    upload_path(n.id).unlink(missing_ok=True)
    n.upload_name = None
    if n.text_indexed and (n.file_path or n.full_text_url):
        n.licence_note = default_licence_note(n)
        request_text(s, n)
    elif n.text_indexed:
        drop_text(s, n)
        jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    s.flush()


def _pages_from_upload(n: Norm) -> list[TextPage]:
    path = upload_path(n.id)
    if not path.is_file():
        raise LoadError("Das hochgeladene PDF fehlt im Datenordner. Bitte neu hochladen.")
    try:
        out = extract(path.read_bytes(), "pdf", path=n.upload_name)
    except ExtractError as exc:
        raise LoadError(str(exc)) from exc
    return [(p.label, p.text, None) for p in out.pages]


MAX_FOLDER_FILES = 200


def nas_documents(s: Session, path: str) -> tuple[str, list[Document]]:
    """("datei", [doc]) when the path is a file in the index, ("ordner", docs below it) when it is a folder, else
    ("", [])."""
    path = path.strip().strip("/")
    doc = s.scalars(select(Document).where(Document.rel_path == path)).first()
    if doc is not None:
        return "datei", [doc]
    like = path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
    docs = list(s.scalars(select(Document).where(Document.rel_path.like(like, escape="\\"))
                          .order_by(Document.rel_path).limit(MAX_FOLDER_FILES + 1)))
    return ("ordner", docs) if docs else ("", [])


def _pages_from_nas(s: Session, n: Norm) -> list[TextPage]:
    kind, docs = nas_documents(s, n.file_path or "")
    if not docs:
        raise LoadError("Datei oder Ordner ist noch nicht im Index. Sie werden beim nächsten Abgleich gelesen.")
    if len(docs) > MAX_FOLDER_FILES:
        raise LoadError(f"Der Ordner hat mehr als {MAX_FOLDER_FILES} Dateien. Bitte einen engeren Ordner wählen.")
    out = []
    for doc in docs:
        pages = s.scalars(select(DocumentPage).where(DocumentPage.document_id == doc.id).order_by(DocumentPage.page_no))
        for p in pages:
            # In a folder, a page names its file too: "SIA 265.pdf, S. 4".
            label = f"{doc.name}, {p.label}" if kind == "ordner" else p.label
            out.append((label, p.text, doc.id))
    return out


def link_copy_path(norm_id) -> Path:
    """The PDF behind a public link, kept while its text is in the index so the details page can show it inline."""
    return app_settings().data_dir / "grundlagen" / f"{norm_id}-quelle.pdf"


def document_path(n: Norm) -> Path | None:
    """The PDF to show inline: the uploaded copy, else the kept copy of the public link, else None."""
    if n.upload_name and upload_path(n.id).is_file():
        return upload_path(n.id)
    if n.text_indexed and link_copy_path(n.id).is_file():
        return link_copy_path(n.id)
    return None


def _pages_from_url(url: str, client: httpx.Client | None, norm_id=None) -> list[TextPage]:
    data, ext = _download(url, client)
    if ext == "pdf" and norm_id is not None:
        path = link_copy_path(norm_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    try:
        out = extract(data, ext, path=url)
    except ExtractError as exc:
        raise LoadError(str(exc)) from exc
    return [(p.label, p.text, None) for p in out.pages]


def load_text(s: Session, n: Norm, client: httpx.Client | None = None) -> int:
    """Read the entry's full text into norm_page: from the uploaded copy, else the office's file on the NAS, else
    its public link. Returns the number of pages. Raises LoadError; the caller stores it on the entry."""
    err = check_full_text(n.code, n.publisher, n.full_text_url, n.file_path, True, get_settings(s)["paid_full_text"],
                          uploaded=bool(n.upload_name))
    if err:
        raise LoadError(err)
    if n.upload_name:
        pages = _pages_from_upload(n)
    elif n.file_path:
        pages = _pages_from_nas(s, n)
    elif n.full_text_url:
        pages = _pages_from_url(n.full_text_url, client, n.id)
    else:
        raise LoadError("Kein Volltext-Link und keine Datei im Büroarchiv.")
    pages = [(label, text_, doc_id) for label, text_, doc_id in pages if text_.strip()]
    if not pages:
        raise LoadError("Kein Text gefunden (leere oder gescannte Datei ohne Texterkennung).")
    s.execute(delete(NormPage).where(NormPage.norm_id == n.id))
    for i, (label, text_, doc_id) in enumerate(pages, start=1):
        s.add(NormPage(norm_id=n.id, page_no=i, label=label[:100] or f"S. {i}", text=text_, document_id=doc_id))
    n.text_status, n.text_error, n.text_pages = "geladen", None, len(pages)
    n.text_loaded_at = datetime.now(UTC)
    s.flush()
    return len(pages)


def drop_text(s: Session, n: Norm) -> None:
    """Back to link-only: the stored text and the kept copy of the linked PDF go; the link, an uploaded file and the
    licence note stay."""
    s.execute(delete(NormPage).where(NormPage.norm_id == n.id))
    link_copy_path(n.id).unlink(missing_ok=True)
    n.text_indexed = False
    n.text_status, n.text_error, n.text_pages, n.text_loaded_at = None, None, 0, None
    s.flush()


def request_text(s: Session, n: Norm) -> None:
    """Mark the entry as waiting and queue the loader."""
    if not n.licence_note:
        n.licence_note = default_licence_note(n)
    n.text_status, n.text_error = "wartet", None
    s.flush()
    jobs.enqueue(s, kind="grundlagen.load_text", payload={"norm_id": str(n.id)}, dedupe_key=str(n.id))


@jobs.handler("grundlagen.load_text")
def load_text_job(ctx: JobContext) -> dict:
    """One entry (payload norm_id), or every entry switched to full text whose text is not loaded yet."""
    loaded, failed = 0, 0
    with session_scope() as s:
        if ctx.payload.get("norm_id"):
            n = s.get(Norm, ctx.payload["norm_id"])
            if n is None:
                raise PermanentJobError("Eintrag gibt es nicht mehr.")
            todo = [n] if n.text_indexed else []
        else:
            todo = list(s.scalars(select(Norm).where(Norm.text_indexed.is_(True),
                                                     Norm.text_status.is_distinct_from("geladen"))))
        with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            for n in todo:
                try:
                    pages = load_text(s, n, client)
                    log.info("%s %s: %d Seiten Volltext geladen", n.code, n.edition, pages)
                    loaded += 1
                except LoadError as exc:
                    n.text_status, n.text_error = "fehler", str(exc)[:500]
                    log.warning("%s %s: %s", n.code, n.edition, exc)
                    failed += 1
        if todo:
            jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    return {"loaded": loaded, "failed": failed}


# --- "Zitiert in" ---------------------------------------------------------------------------------------------------

_CACHE: dict[tuple, tuple[float, int]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_SECONDS = 120


def citation_query(code: str) -> str:
    """The number as a phrase: "SIA 265" finds "SIA 265" and "SIA 265:2021", not "SIA 2650"."""
    return '"' + code.replace('"', " ").strip() + '"'


def count_citations(codes: list[str], groups: list[str], hidden_projects: list[str]) -> dict[str, int]:
    """Files this person can see that mention each number. Cached for two minutes per person's groups."""
    index = get_index()
    searcher = Searcher(index)
    key_base = (tuple(sorted(groups)), tuple(sorted(hidden_projects)), index.num_docs())
    now = time.monotonic()
    out: dict[str, int] = {}
    for code in codes:
        key = (*key_base, code)
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
        if hit and now - hit[0] < _CACHE_SECONDS:
            out[code] = hit[1]
            continue
        n = searcher.count_files(citation_query(code), groups=groups, hidden_projects=hidden_projects)
        with _CACHE_LOCK:
            if len(_CACHE) > 20_000:
                _CACHE.clear()
            _CACHE[key] = (now, n)
        out[code] = n
    return out


_ARTICLE = re.compile(r"\b(Art\.|Artikel|Ziff\.|Ziffer|Kap\.|Kapitel|Anhang|§)\s*(\d+[a-z]?(?:\.\d+)*)", re.I)
_SHORT = {"artikel": "Art.", "ziffer": "Ziff.", "kapitel": "Kap."}


def cited_where(snippet: str, page_label: str | None) -> str:
    """"Art. 19" or "Ziff. 3.1" found next to the hit, else the page ("S. 4"), else empty."""
    text_ = html.unescape(re.sub(r"<[^>]+>", "", snippet or ""))
    m = _ARTICLE.search(text_)
    if m:
        word = _SHORT.get(m.group(1).lower(), m.group(1))
        return f"{word} {m.group(2)}"
    return f"S. {page_label}" if page_label else ""


# --- notes under the title and deadline alerts ----------------------------------------------------------------------

def deadline_note(n: Norm, today: date) -> str | None:
    if n.deadline is None or n.deadline < today or (n.deadline - today).days > SHOW_DEADLINE_DAYS:
        return None
    days = (n.deadline - today).days
    remind = n.deadline - timedelta(days=REMIND_DAYS)
    when = "heute" if days == 0 else ("morgen" if days == 1 else f"in {days} Tagen")
    if remind > today:
        return f"Frist {when}, Erinnerung am {remind.strftime('%d.%m.')}"
    return f"Frist {when} ({n.deadline.strftime('%d.%m.%Y')})"


def deadline_alerts(s: Session, today: date | None = None) -> int:
    """One alert per entry whose deadline is REMIND_DAYS or fewer days away (contracts, permits, notice periods)."""
    today = today or date.today()
    added = 0
    rows = s.scalars(select(Norm).where(Norm.deadline.is_not(None), Norm.deadline >= today,
                                        Norm.deadline <= today + timedelta(days=REMIND_DAYS)))
    for n in rows:
        days = (n.deadline - today).days
        added += nm.add_alert(s, kind="deadline", norm_id=n.id,
                              title=f"Frist {n.code} {n.title}: {n.deadline.strftime('%d.%m.%Y')}",
                              body=f"Noch {days} Tage. Prüfe, ob gekündigt, verlängert oder gehandelt werden muss.",
                              dedupe_key=f"deadline:{n.id}:{n.deadline.isoformat()}")
    return added


@jobs.handler("grundlagen.check_deadlines")
def check_deadlines(ctx: JobContext) -> dict:
    with session_scope() as s:
        return {"alerts": deadline_alerts(s)}
