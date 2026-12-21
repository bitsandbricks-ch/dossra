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


FETCHERS: dict[str, Callable[[list[str]], list[Entry]]] = {
    "ch.ausschreibungen": fetch_simap,
}

# Shown under a part's result group in search, as its terms ask.
NOTES: dict[str, str] = {
    "ch.ausschreibungen": SIMAP_NOTE,
}
