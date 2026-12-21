"""Where a watch gets its "has it changed?" answer from (docs/grundlagen.md, "Änderungen automatisch verfolgen").

Every watch has a ``source``:

- ``fedlex``: Swiss federal law. One SPARQL query to fedlex.data.admin.ch per run asks for the newest consolidation
  date (``jolux:dateApplicability``) of every watched act. A newer date, also one that applies only in the future,
  is a new version.
- ``eurlex``: EU law. One SPARQL query to the EU Publications Office (Cellar) asks for the newest consolidated
  version (CELEX ``02016R0679-20180525``) of every watched act.
- ``rss``: a news feed, such as the VKF fire rules (bsvonline.ch). An item newer than the last one seen is a change.
- ``seite``: any other public page. Its text is fingerprinted; a different fingerprint is a change.

Only dates, version numbers, feed titles and links are read and kept, never the text of a law or rule.

``ensure_auto_watches`` gives every free Grundlagen entry with a Fedlex or EUR-Lex link its own watch, and adds the
VKF feed once when the register has a VKF entry. Paid standards (SIA, SN, EN, ISO, DIN, VSS) are never checked.
"""

from __future__ import annotations

import re
from datetime import date
from email.utils import parsedate_to_datetime

import httpx
from defusedxml import ElementTree as ET
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.models import Norm, Watch

SOURCES = ("fedlex", "eurlex", "rss", "seite")
SOURCE_LABELS = {"fedlex": "Fedlex", "eurlex": "EUR-Lex", "rss": "Newsfeed", "seite": "Seite"}

FEDLEX_SPARQL = "https://fedlex.data.admin.ch/sparqlendpoint"
CELLAR_SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
VKF_FEED = "https://www.bsvonline.ch/rss/de.xml"
VKF_FEED_NAME = "VKF Brandschutzvorschriften: Aktuell"

BATCH = 50  # acts per SPARQL query

_FEDLEX_ELI = re.compile(r"fedlex(?:\.data)?\.admin\.ch/eli/(cc/[0-9]+/[0-9_]+)", re.I)
_EURLEX_ELI = re.compile(r"eur-lex\.europa\.eu/eli/(reg|dir|dec|reg_impl|reg_del|dir_impl|dir_del|dec_impl|dec_del)"
                         r"/(\d{4})/(\d+)", re.I)
_CELEX = re.compile(r"CELEX(?::|%3A)\s*([0-9][0-9]{4}[A-Z]{1,2}[0-9]{4})", re.I)
_ELI_TYPE = {"reg": "R", "dir": "L", "dec": "D"}


# --- telling sources apart -----------------------------------------------------------------------------------------

def fedlex_eli(url: str | None) -> str | None:
    """``https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/de#art_3`` -> ``cc/1979/1573_1573_1573``."""
    m = _FEDLEX_ELI.search(url or "")
    return m.group(1) if m else None


def celex(url: str | None) -> str | None:
    """The CELEX number of an EU act from an EUR-Lex link: ``…/eli/reg/2016/679/oj`` -> ``32016R0679``."""
    url = url or ""
    m = _CELEX.search(url)
    if m:
        return m.group(1).upper()
    m = _EURLEX_ELI.search(url)
    if m:
        kind = _ELI_TYPE.get(m.group(1).lower().split("_")[0])
        return f"3{m.group(2)}{kind}{int(m.group(3)):04d}" if kind else None
    return None


def detect_source(url: str) -> str:
    if fedlex_eli(url):
        return "fedlex"
    if celex(url):
        return "eurlex"
    low = url.lower()
    if low.endswith((".xml", ".rss", ".atom")) or "/rss" in low or "/feed" in low:
        return "rss"
    return "seite"


def version_link(source: str, url: str, version: str | None) -> str:
    """Where people read the new version."""
    if source == "fedlex" and version and (eli := fedlex_eli(url)):
        return f"https://www.fedlex.admin.ch/eli/{eli}/{version.replace('-', '')}/de"
    if source == "eurlex" and version:
        return f"https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:{version}"
    return url


def version_text(source: str, version: str) -> str:
    """How a version reads in an alert: "Fassung vom 01.07.2026"."""
    if source == "fedlex":
        return f"Fassung gültig ab {_ch_date(version)}"
    if source == "eurlex":
        m = re.search(r"-(\d{4})(\d{2})(\d{2})$", version)
        return f"konsolidierte Fassung vom {m.group(3)}.{m.group(2)}.{m.group(1)}" if m else version
    return version


def _ch_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso


# --- automatic watches ---------------------------------------------------------------------------------------------

def ensure_auto_watches(s: Session) -> int:
    """Give every free, current Grundlagen entry with a Fedlex or EUR-Lex link a watch; add the VKF feed once when
    the register has a VKF entry. Entries that already have a watch (also a paused one) are left alone, so pausing
    a watch keeps it off. Returns the number of watches added."""
    from . import grundlagen as gl  # grundlagen imports norms, norms imports this module

    added = 0
    watched = set(s.scalars(select(Watch.norm_id).where(Watch.norm_id.is_not(None))))
    entries = s.scalars(select(Norm).where(Norm.full_text_url.is_not(None),
                                           Norm.status.not_in(("ersetzt", "zurückgezogen"))))
    for n in entries:
        if gl.is_paid(n.code, n.publisher):
            continue
        source = detect_source(n.full_text_url)
        if source not in ("fedlex", "eurlex") or n.id in watched:
            continue
        s.add(Watch(name=f"{n.code} {n.title}"[:200], url=n.full_text_url, norm_id=n.id, source=source, auto=True))
        watched.add(n.id)
        added += 1
    has_vkf = s.scalar(select(Norm.id).where(or_(func.upper(Norm.publisher) == "VKF", Norm.code.ilike("VKF%"),
                                                 Norm.full_text_url.ilike("%bsvonline.ch%"))).limit(1)) is not None
    if has_vkf and s.scalar(select(Watch.id).where(Watch.url == VKF_FEED).limit(1)) is None:
        s.add(Watch(name=VKF_FEED_NAME, url=VKF_FEED, source="rss", auto=True))
        added += 1
    s.flush()
    return added


# --- fetching ------------------------------------------------------------------------------------------------------

def _sparql(client: httpx.Client, endpoint: str, query: str) -> list[dict]:
    r = client.post(endpoint, data={"query": query}, headers={"Accept": "application/sparql-results+json"})
    r.raise_for_status()
    return r.json()["results"]["bindings"]


def fedlex_latest(client: httpx.Client, elis: list[str]) -> dict[str, str]:
    """ELI (``cc/1979/1573_1573_1573``) -> newest consolidation date (``2026-07-01``). Unknown ELIs are missing."""
    out: dict[str, str] = {}
    for i in range(0, len(elis), BATCH):
        values = " ".join(f"<https://fedlex.data.admin.ch/eli/{e}>" for e in elis[i:i + BATCH])
        query = ("PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#>\n"
                 f"SELECT ?act (MAX(?d) AS ?latest) WHERE {{ VALUES ?act {{ {values} }} "
                 "?c jolux:isMemberOf ?act ; jolux:dateApplicability ?d . } GROUP BY ?act")
        for row in _sparql(client, FEDLEX_SPARQL, query):
            out[row["act"]["value"].split("/eli/", 1)[1]] = row["latest"]["value"][:10]
    return out


def eurlex_latest(client: httpx.Client, celexes: list[str]) -> dict[str, str]:
    """CELEX (``32016R0679``) -> newest consolidated version (``02016R0679-20160504``). Acts never consolidated are
    missing."""
    out: dict[str, str] = {}
    for i in range(0, len(celexes), BATCH):
        values = " ".join(f'"{c}"^^xsd:string' for c in celexes[i:i + BATCH])
        query = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>\n"
                 "PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
                 f"SELECT ?celex (MAX(STR(?cc)) AS ?latest) WHERE {{ VALUES ?celex {{ {values} }} "
                 "?act cdm:resource_legal_id_celex ?celex . "
                 "?cons cdm:act_consolidated_consolidates_resource_legal ?act ; cdm:resource_legal_id_celex ?cc . "
                 'FILTER(STRSTARTS(STR(?cc), CONCAT("0", SUBSTR(STR(?celex), 2), "-"))) } GROUP BY ?celex')
        for row in _sparql(client, CELLAR_SPARQL, query):
            out[row["celex"]["value"]] = row["latest"]["value"]
    return out


def feed_items(xml_text: str) -> list[dict]:
    """Items of an RSS 2.0 or Atom feed, newest first: ``{"date": "2026-11-24", "title": ..., "link": ...}``.
    Items without a readable date are left out."""
    root = ET.fromstring(xml_text.lstrip("\ufeff").encode())
    atom = "{http://www.w3.org/2005/Atom}"
    items = []
    for it in root.iter("item"):
        items.append((it.findtext("pubDate"), it.findtext("title"), it.findtext("link")))
    for it in root.iter(f"{atom}entry"):
        link = it.find(f"{atom}link")
        items.append((it.findtext(f"{atom}updated") or it.findtext(f"{atom}published"), it.findtext(f"{atom}title"),
                      link.get("href") if link is not None else None))
    out = []
    for when, title, link in items:
        day = _feed_date(when)
        if day:
            out.append({"date": day, "title": (title or "").strip()[:300], "link": (link or "").strip()})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def _feed_date(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        pass
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None
