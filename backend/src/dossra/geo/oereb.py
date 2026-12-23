"""ÖREB cadastre (Kataster der öffentlich-rechtlichen Eigentumsbeschränkungen), extract version 2.0.

Each canton runs its own service with the same federal interface (Weisung "ÖREB-Kataster – DATA-Extract" and
"Aufruf des Webservice", cadastre-manual.admin.ch). Which service answers for a place is listed in the geo.admin.ch
layer ``ch.swisstopo-vd.stand-oerebkataster`` (field ``oereb_webservice``). Every service must answer over HTTPS
without authentication. The PDF is the official extract; the JSON summary shown in Dossra is a research aid only.

Calls used:
  {base}/getegrid/json/?EN=2600000,1200000      parcels at a point (egrid, number, identDN, type)
  {base}/extract/json/?EGRID=CH...&LANG=de       extract as JSON
  {base}/extract/pdf/?EGRID=CH...&LANG=de        official extract as PDF
"""

from __future__ import annotations

import re

import httpx

from . import geoadmin
from .geoadmin import GeoError

STATUS_LAYER = "ch.swisstopo-vd.stand-oerebkataster"


def service_for(c: httpx.Client, e: float, n: float) -> dict | None:
    """The ÖREB service responsible for a point: {base, municipality, bfs_nr, canton} or None."""
    for f in geoadmin.identify(c, [STATUS_LAYER], e, n):
        a = f.attributes
        base = (a.get("oereb_webservice") or "").strip()
        if base:
            return {"base": base.rstrip("/"), "municipality": a.get("gemeindename"), "bfs_nr": a.get("bfs_nr"),
                    "canton": a.get("kanton")}
    return None


def _get(c: httpx.Client, url: str, params: dict) -> httpx.Response:
    try:
        r = c.get(url, params=params)
        r.raise_for_status()
        return r
    except httpx.HTTPError as exc:
        raise GeoError(f"ÖREB {url.split('/')[2]}: {type(exc).__name__}") from exc


def getegrid(c: httpx.Client, base: str, e: float, n: float) -> list[dict]:
    r = _get(c, f"{base}/getegrid/json/", {"EN": f"{e:.2f},{n:.2f}"})
    try:
        data = r.json()
    except ValueError as exc:
        raise GeoError("ÖREB getegrid: keine JSON-Antwort") from exc
    items = data.get("GetEGRIDResponse", data) if isinstance(data, dict) else data
    return [{"egrid": i.get("egrid"), "number": i.get("number"), "identdn": i.get("identDN"), "type": i.get("type")}
            for i in (items if isinstance(items, list) else []) if isinstance(i, dict)]


def extract_json(c: httpx.Client, base: str, egrid: str) -> dict:
    r = _get(c, f"{base}/extract/json/", {"EGRID": egrid, "LANG": "de"})
    try:
        return r.json()
    except ValueError as exc:
        raise GeoError("ÖREB extract: keine JSON-Antwort") from exc


def extract_pdf(c: httpx.Client, base: str, egrid: str) -> bytes:
    r = _get(c, f"{base}/extract/pdf/", {"EGRID": egrid, "LANG": "de"})
    if not r.content.startswith(b"%PDF"):
        raise GeoError("ÖREB extract: Antwort ist kein PDF")
    return r.content


# --- reading the extract ----------------------------------------------------------------------------------------------

def text(value, lang: str = "de") -> str:
    """Localised text in any of the shapes the services use: "x", {"Text": "x"}, [{"Language": "de", "Text": "x"}],
    {"LocalisedText": [...]}."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "LocalisedText" in value:
            return text(value["LocalisedText"], lang)
        if "Text" in value:
            return text(value["Text"], lang)
        return ""
    if isinstance(value, list):
        items = [v for v in value if isinstance(v, dict)]
        for v in items:
            if (v.get("Language") or "").lower() == lang:
                return text(v.get("Text"), lang)
        return text(items[0].get("Text"), lang) if items else ""
    return str(value)


_ROMAN = re.compile(r"\b(I{1,3}|IV)\b")
_ZONE_CODE = re.compile(r"^[A-ZÄÖÜ][A-Za-zÄÖÜäöü]{0,4}\d{0,2}[a-z]?$")
_ZONE_IN_LEGEND = re.compile(r"\(([A-ZÄÖÜ][A-Za-zÄÖÜäöü]{0,4}\s?\d{0,2}[a-z]?)\)")


def zone_code(type_code: str | None, legend: str) -> str | None:
    """Short zone code for search (zone:W3): the type code when it looks like one, else "(W3)" from the legend."""
    tc = (type_code or "").strip()
    if tc and _ZONE_CODE.match(tc) and any(ch.isalpha() for ch in tc):
        return tc
    m = _ZONE_IN_LEGEND.search(legend or "")
    return m.group(1).replace(" ", "") if m else None


def _base_zone(items: list[dict]) -> dict | None:
    """The land-use item that is the parcel's zone (Grundnutzung), not an overlay such as a hazard zone or a planning
    perimeter. Services that name the sub-theme are taken at their word. Others (Schwyz) only give a type code that
    starts with the federal land-use model's main use: 1 to 4 = base use (11 Wohnzonen, 21 Landwirtschaftszonen, ...),
    5 and up = overlays, lines and points. On several base zones the largest counts."""
    named = [i for i in items if "grundnutzung" in (i["sub_theme"] or i["theme"]).lower() and (i["area"] or 0) > 0]
    numbered = [i for i in items if re.match(r"\d{2}", i["type_code"] or "")]
    base = named or ([i for i in numbered if i["type_code"][0] in "1234"] if numbered else items)
    return max(base, key=lambda i: i["area"] or 0, default=None)


def summarize(data: dict) -> dict:
    """The parts of an extract that Dossra shows: real estate, themes (affected or not), zone, noise level."""
    ex = data.get("GetExtractByIdResponse", data).get("extract", data) if isinstance(data, dict) else {}
    re_ = ex.get("RealEstate") or {}
    restrictions = re_.get("RestrictionOnLandownership") or []

    themes: dict[str, dict] = {}
    for t in ex.get("ConcernedTheme") or []:
        themes[t.get("Code", "")] = {"code": t.get("Code", ""), "name": text(t.get("Text")), "affected": True,
                                     "items": []}
    for r in restrictions:
        th = r.get("Theme") or {}
        code = th.get("Code", "")
        entry = themes.setdefault(code, {"code": code, "name": text(th.get("Text")), "affected": True, "items": []})
        legend = text(r.get("LegendText"))
        docs = []
        for d in r.get("LegalProvisions") or []:
            url = text(d.get("TextAtWeb"))
            if url:
                docs.append({"title": text(d.get("Title")) or "Dokument", "url": url})
        entry["items"].append({"legend": legend, "type_code": r.get("TypeCode"), "area": r.get("AreaShare"),
                               "documents": docs, "sub_theme": text((r.get("SubTheme") or {}).get("Text"))
                               if isinstance(r.get("SubTheme"), dict) else (r.get("SubTheme") or "")})
    not_affected = [{"code": t.get("Code", ""), "name": text(t.get("Text")), "affected": False, "items": []}
                    for t in ex.get("NotConcernedTheme") or [] if t.get("Code", "") not in themes]

    zone = es = None
    zone_label = None
    reglement = []
    land_use: list[dict] = []
    for code, t in themes.items():
        if code.startswith("ch.Nutzungsplanung"):
            for it in t["items"]:
                land_use.append({**it, "theme": code})
                reglement += it["documents"]
        if code.startswith("ch.Laermempfindlichkeitsstufen"):
            for it in t["items"]:
                m = _ROMAN.search(it["legend"] or "") or _ROMAN.search(it["type_code"] or "")
                if m:
                    es = m.group(1)
                    break
    base = _base_zone(land_use)
    if base:
        zone, zone_label = zone_code(base["type_code"], base["legend"]), base["legend"]
    seen, docs = set(), []
    for d in reglement:
        if d["url"] not in seen:
            seen.add(d["url"])
            docs.append(d)

    for t in themes.values():
        t["summary"] = ", ".join(dict.fromkeys(i["legend"] for i in t["items"] if i["legend"])) or "betroffen"
    return {
        "egrid": re_.get("EGRID"), "number": re_.get("Number"), "identdn": re_.get("IdentDN"),
        "municipality": text(re_.get("MunicipalityName") or re_.get("Municipality")), "canton": re_.get("Canton"),
        "area": re_.get("LandRegistryArea"), "created": ex.get("CreationDate"),
        "zone": zone, "zone_label": zone_label, "es": es, "documents": docs[:6],
        "themes": list(themes.values()) + not_affected,
    }
