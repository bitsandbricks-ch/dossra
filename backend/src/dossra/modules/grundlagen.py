"""Grundlagen: norms, laws, the office's own rules and contracts in one list (board "Idee 14", docs/grundlagen.md).

Every entry is a row of the norm register (core.models.Norm) with a pack. This module holds the rules that belong to
the Grundlagen view:

- which pack an entry falls into when nobody chose one (by its number),
- paid standards (SIA, SN, EN, ISO, DIN) stay register-only: they never get a full-text link or file,
- "Zitiert in": how many of *your* files mention the entry's number (search index, NAS permissions applied),
- the short note under the title: an open alert, or a contract deadline coming up,
- deadline alerts for contracts (daily job ``grundlagen.check_deadlines``).
"""

from __future__ import annotations

import html
import re
import threading
import time
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import jobs
from ..core.db import session_scope
from ..core.jobs import JobContext
from ..core.models import NORM_PACKS, Norm
from ..search.index import get_index
from ..search.service import Searcher
from . import norms as nm

PACK_LABELS = {
    "bau_ch": "Bau CH",
    "recht_ch": "Recht CH",
    "technik": "Technik",
    "eu_recht": "EU-Recht",
    "eigene": "Eigene Vorgaben",
    "vertraege": "Verträge und Fristen",
}
assert set(PACK_LABELS) == set(NORM_PACKS)

# Standards you pay for. Dossra keeps only the register entry for them: never their text, never a link that would
# stand in for it (SIA licence, docs/norms.md). The publisher's viewer link (viewer_url) is fine.
PAID_PREFIXES = ("SIA", "SN", "EN", "ISO", "DIN", "VSS")
PAID_PUBLISHERS = {"SIA", "SNV", "SN", "ISO", "DIN", "CEN", "VSS"}

# How long before a contract deadline the reminder comes, and how far ahead the list shows it.
REMIND_DAYS = 30
SHOW_DEADLINE_DAYS = 180


def is_paid(code: str, publisher: str | None) -> bool:
    first = re.split(r"[\s\-/]", (code or "").strip(), maxsplit=1)[0].upper()
    return first in PAID_PREFIXES or (publisher or "").strip().upper() in PAID_PUBLISHERS


def default_pack(code: str, publisher: str | None = None) -> str:
    """The pack for an entry nobody sorted: SN/EN/ISO/DIN -> Technik, SR -> Recht CH, EU -> EU-Recht, else Bau CH."""
    first = re.split(r"[\s\-/]", (code or "").strip(), maxsplit=1)[0].upper()
    if first in ("SN", "EN", "ISO", "DIN"):
        return "technik"
    if first == "SR" or (publisher or "").lower() in ("fedlex", "bund"):
        return "recht_ch"
    if first in ("EU", "EG", "EWG") or (publisher or "").lower() in ("eu", "eur-lex"):
        return "eu_recht"
    return "bau_ch"


def text_mode(n: Norm) -> str:
    """'volltext' when the full text can be opened (public link or office file), else 'register'."""
    if is_paid(n.code, n.publisher):
        return "register"
    return "volltext" if (n.full_text_url or n.file_path) else "register"


def check_full_text(code: str, publisher: str | None, full_text_url: str | None, file_path: str | None) -> str | None:
    """The error text when a paid standard is given a full text, else None."""
    if (full_text_url or file_path) and is_paid(code, publisher):
        return (f"{code} ist eine bezahlte Norm: Dossra führt sie nur als Register (Nummer, Ausgabe, Status). "
                "Kein Volltext-Link und keine Datei.")
    return None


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
