"""Fetchers for parts with ``mode="feed"``: they read a public source and return entries for ``data_item``.

A fetcher is a plain function ``fetch(cantons) -> list[Entry]``. It must only send what the source needs (here the
canton codes and a date range), never anything from the office's files. Register it in ``FETCHERS``.

simap.ch: the public read API of the new simap (2024), documented in its OpenAPI file
https://www.simap.ch/api/specifications/simap.yaml. Reading needs no account. Terms (13.11.2023): show contents
unchanged, apart from own texts, with the note that this is not an official publication (see ``SIMAP_NOTE``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import httpx

USER_AGENT = "Dossra/0.1 (public data modules)"

SIMAP_API = "https://www.simap.ch/api/publications/v2/project/project-search"
SIMAP_PAGE = "https://www.simap.ch/de/project-detail/{id}"
SIMAP_NOTE = ("Keine amtliche Publikation. Massgebend sind die auf www.simap.ch veröffentlichten Daten.")
# How far back the daily fetch looks, and how many result pages (20 each) it reads at most.
SIMAP_DAYS = 60
SIMAP_MAX_PAGES = 15

PUB_TYPES = {
    "tender": "Ausschreibung",
    "advance_notice": "Vorankündigung",
    "award": "Zuschlag",
    "award_tender": "Zuschlag",
    "direct_award": "Freihändige Vergabe",
    "selective_offering_phase": "Präqualifikation",
    "revocation": "Widerruf",
    "abandonment": "Abbruch",
    "participant_selection": "Teilnehmerauswahl",
    "correction": "Berichtigung",
}


@dataclass
class Entry:
    external_id: str
    title: str
    summary: str | None = None
    kind: str | None = None
    published: date | None = None
    place: str | None = None
    canton: str | None = None
    url: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


class FetchError(Exception):
    """The source could not be read. The message is German and shown on the page."""


def _text(value: Any) -> str | None:
    """simap texts are {"de": ..., "fr": ..., "it": ..., "en": ...}, often partly empty. German first."""
    if isinstance(value, str):
        return value or None
    if isinstance(value, dict):
        for lang in ("de", "fr", "it", "en"):
            if value.get(lang):
                return str(value[lang])
    return None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def simap_entry(project: dict) -> Entry | None:
    """One project from the search answer -> an entry. None when it has no id."""
    pid = project.get("id")
    if not pid:
        return None
    address = project.get("orderAddress") or {}
    office = _text(project.get("procOfficeName"))
    number = project.get("projectNumber")
    summary = " · ".join(x for x in (office, f"Projekt {number}" if number else None) if x) or None
    return Entry(
        external_id=str(pid),
        title=_text(project.get("title")) or f"Projekt {number or pid}",
        summary=summary,
        kind=PUB_TYPES.get(project.get("pubType") or "", project.get("pubType")),
        published=_date(project.get("publicationDate")),
        place=" ".join(x for x in (address.get("postalCode"), address.get("city")) if x) or None,
        canton=(address.get("cantonId") or None),
        url=SIMAP_PAGE.format(id=pid),
        data={k: project.get(k) for k in ("projectNumber", "projectType", "processType", "publicationId",
                                          "publicationNumber", "pubType", "corrected")},
    )


def fetch_simap(cantons: list[str], *, today: date | None = None, client: httpx.Client | None = None) -> list[Entry]:
    """Tenders and awards of the last SIMAP_DAYS days whose order address is in one of ``cantons``."""
    if not cantons:
        raise FetchError("Kein Kanton eingeschaltet. Schalte einen Kanton ein, damit Ausschreibungen abgefragt werden.")
    today = today or date.today()
    params: list[tuple[str, str]] = [("lang", "de"), ("newestPublicationFrom", str(today - timedelta(days=SIMAP_DAYS))),
                                     ("newestPublicationUntil", str(today))]
    params += [("orderAddressCantons", c) for c in cantons]
    own = client is None
    client = client or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    out: list[Entry] = []
    try:
        last_item: str | None = None
        for _page in range(SIMAP_MAX_PAGES):
            page_params = params + ([("lastItem", last_item)] if last_item else [])
            try:
                r = client.get(SIMAP_API, params=page_params)
                r.raise_for_status()
                body = r.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise FetchError(f"simap.ch nicht erreichbar ({type(exc).__name__}).") from exc
            projects = body.get("projects") or []
            out += [e for e in (simap_entry(p) for p in projects) if e is not None]
            pagination = body.get("pagination") or {}
            next_item = pagination.get("lastItem")
            if not projects or not next_item or next_item == last_item:
                break
            last_item = str(next_item)
    finally:
        if own:
            client.close()
    return out


# --- Amtsblattportal (SECO): building applications ----------------------------------------------------------------
#
# Public read API of amtsblattportal.ch, no account. AGB of 07.06.2024, section 3: the API is offered for data
# transfer, use is allowed also commercially; name the source and say it is not an official publication
# (``AMTSBLATT_NOTE``); personal data per Art. 11 Abs. 3 VSHAB. We read only the list (meta: title, office, date,
# number), never the publication text with the names of applicants and owners, and drop an entry when it expires.

AMTSBLATT_API = "https://www.amtsblattportal.ch/api/v1/publications"
AMTSBLATT_PAGE = "https://{host}/#!/search/publications/detail/{id}"
AMTSBLATT_NOTE = ("Quelle: Amtsblattportal. Dies ist keine amtliche Veröffentlichung. Massgebend sind die vom SECO "
                  "mit einer elektronischen Signatur oder einem elektronischen Siegel versehenen Daten im "
                  "Amtsblattportal.")
AMTSBLATT_DAYS = 60
AMTSBLATT_PAGE_SIZE = 100
AMTSBLATT_MAX_PAGES = 30  # Zürich alone has over 1000 in 60 days
# Canton -> (tenant, sub-rubric for building applications, gazette host). To add a canton: find its tenant and the
# sub-rubric named "Baugesuch" on amtsblattportal.ch (a publication's XML shows both).
AMTSBLATT_CANTONS: dict[str, tuple[str, str, str]] = {
    "SZ": ("kabsz", "BA-SZ05", "amtsblatt.sz.ch"),
    "OW": ("kabow", "BA-OW05", "amtsblatt.ow.ch"),
    "NW": ("kabnw", "BA-NW05", "amtsblatt.nw.ch"),
    "ZH": ("kabzh", "BP-ZH01", "amtsblatt.zh.ch"),
    "ZG": ("kabzg", "BP-ZG10", "amtsblatt.zg.ch"),
}


def amtsblatt_entry(item: dict, host: str) -> Entry | None:
    """One publication from the list -> an entry. Only the list's meta data is read: no names are in it."""
    meta = item.get("meta") or {}
    pid = meta.get("id")
    if not pid:
        return None
    title = _text(meta.get("title")) or meta.get("publicationNumber") or "Baugesuch"
    office = (meta.get("registrationOffice") or {})
    expires = _date(meta.get("expirationDate"))
    return Entry(
        external_id=str(pid),
        title=title,
        summary=" · ".join(x for x in (office.get("displayName"), meta.get("publicationNumber")) if x) or None,
        kind="Baugesuch",
        published=_date(meta.get("publicationDate")),
        place=" ".join(x for x in (office.get("swissZipCode"), office.get("town")) if x) or None,
        canton=((meta.get("cantons") or [None])[0]),
        url=AMTSBLATT_PAGE.format(host=host, id=pid),
        data={"publicationNumber": meta.get("publicationNumber"), "subRubric": meta.get("subRubric"),
              "municipalityId": office.get("municipalityId"),
              "expires": expires.isoformat() if expires else None},
    )


def fetch_amtsblatt(cantons: list[str], *, today: date | None = None,
                    client: httpx.Client | None = None) -> list[Entry]:
    """Building applications of the last AMTSBLATT_DAYS days in the cantons that are on and on the portal.
    Expired publications (past their expiration date) are left out, so the next run removes them."""
    known = [c for c in cantons if c in AMTSBLATT_CANTONS]
    if not known:
        raise FetchError("Kein eingeschalteter Kanton veröffentlicht Baugesuche über das Amtsblattportal "
                         f"(bisher: {', '.join(AMTSBLATT_CANTONS)}).")
    today = today or date.today()
    own = client is None
    client = client or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    out: list[Entry] = []
    try:
        for canton in known:
            tenant, sub, host = AMTSBLATT_CANTONS[canton]
            for page in range(AMTSBLATT_MAX_PAGES):
                params = [("publicationStates", "PUBLISHED"), ("tenant", tenant), ("subRubrics", sub),
                          ("publicationDate.start", str(today - timedelta(days=AMTSBLATT_DAYS))),
                          ("publicationDate.end", str(today)),
                          ("pageRequest.size", str(AMTSBLATT_PAGE_SIZE)), ("pageRequest.page", str(page))]
                try:
                    r = client.get(AMTSBLATT_API, params=params)
                    r.raise_for_status()
                    body = r.json()
                except (httpx.HTTPError, ValueError) as exc:
                    raise FetchError(f"amtsblattportal.ch nicht erreichbar ({type(exc).__name__}).") from exc
                items = body.get("content") or []
                for item in items:
                    e = amtsblatt_entry(item, host)
                    if e is None or (e.data.get("expires") and e.data["expires"] < str(today)):
                        continue
                    out.append(e)
                if len(items) < AMTSBLATT_PAGE_SIZE or (page + 1) * AMTSBLATT_PAGE_SIZE >= (body.get("total") or 0):
                    break
    finally:
        if own:
            client.close()
    return out


FETCHERS: dict[str, Callable[[list[str]], list[Entry]]] = {
    "ch.ausschreibungen": fetch_simap,
    "ch.baugesuche": fetch_amtsblatt,
}

# Feeds whose every run returns all current entries: entries missing from a run (expired) are removed.
REPLACE = {"ch.baugesuche"}

# Shown under a part's result group in search, as its terms ask.
NOTES: dict[str, str] = {
    "ch.ausschreibungen": SIMAP_NOTE,
    "ch.baugesuche": AMTSBLATT_NOTE,
}
