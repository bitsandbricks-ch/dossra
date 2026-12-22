"""geo.admin.ch REST API and WMS (federal spatial data infrastructure).

Terms (checked 2026-12-21, https://www.geo.admin.ch/en/general-terms-of-use-fsdi): free of charge, no key, fair use
(an app with ~20'000 users a day counts as fair use), no high-intensity automated querying, cite the source
("© swisstopo" and the federal office of each layer). Dossra asks once per project and caches the result.

Docs: https://docs.geo.admin.ch and https://api3.geo.admin.ch/services/sdiservices.html. Coordinates are LV95
(EPSG:2056): E (easting, ~2'600'000) and N (northing, ~1'200'000).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import httpx

API = "https://api3.geo.admin.ch/rest/services"
WMS = "https://wms.geo.admin.ch/"
TIMEOUT = 20.0
USER_AGENT = "Dossra (self-hosted office search)"


class GeoError(RuntimeError):
    """A service did not answer or answered with something we cannot read."""


@dataclass
class Feature:
    layer: str
    id: str
    attributes: dict
    geometry: dict | None = field(default=None)


def client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def _get_json(c: httpx.Client, url: str, params: dict) -> dict | list:
    try:
        r = c.get(url, params=params)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise GeoError(f"{url.split('/')[2]}: {type(exc).__name__}") from exc


def _feature(item: dict) -> Feature:
    # esrijson answers carry "attributes", geojson answers "properties"; both are read.
    attrs = item.get("properties") or item.get("attributes") or {}
    return Feature(layer=item.get("layerBodId") or item.get("layerName") or "", id=str(item.get("featureId") or
                   item.get("id") or ""), attributes=attrs, geometry=item.get("geometry"))


def search_locations(c: httpx.Client, text: str, origins: str = "address,parcel", limit: int = 8) -> list[dict]:
    """Address or parcel search. Each hit: label, origin, e, n (LV95)."""
    data = _get_json(c, f"{API}/api/SearchServer", {"searchText": text, "type": "locations", "origins": origins,
                                                     "limit": limit, "sr": 2056})
    out = []
    for item in data.get("results", []) if isinstance(data, dict) else []:
        a = item.get("attrs", {})
        if a.get("y") is None or a.get("x") is None:
            continue
        # The search server names LV95 easting "y" and northing "x" (Swiss surveying convention).
        out.append({"label": (a.get("label") or "").replace("<b>", "").replace("</b>", ""), "origin": a.get("origin"),
                    "e": float(a["y"]), "n": float(a["x"])})
    return out


PARCEL_LABEL_RE = re.compile(r"^(?P<place>.+?) (?P<canton>[A-Z]{2}) (?P<number>\S.*?) \((?P<egrid>CH[0-9A-Z ]+)\)$")
SEARCH_MAX = 50  # the most SearchServer returns for one request


def search_parcels(c: httpx.Client, text: str) -> list[dict]:
    """Parcels for "877", "877 SZ" or "Ingenbohl 877", at most SEARCH_MAX: municipality, canton, number, egrid. The
    search also returns numbers that only start alike (8771), so the caller compares ``number``. Liechtenstein parcels
    have no E-GRID and are left out."""
    out = []
    for hit in search_locations(c, text, origins="parcel", limit=SEARCH_MAX):
        # "Ingenbohl SZ 877 (CH 4140 2322 7702)"
        if m := PARCEL_LABEL_RE.match(hit["label"]):
            out.append({"municipality": m["place"], "canton": m["canton"], "number": m["number"],
                        "egrid": m["egrid"].replace(" ", "")})
    return out


PLACE_LABEL_RE = re.compile(r"^(?:<i>(?P<kind>[^<]*)</i> )?<b>(?P<name>[^<]+)</b>"
                            r"(?: \((?P<canton>[A-Z]{2})\))?(?: - (?P<of>.+))?$")
SETTLEMENTS = {"", "Ort", "Ortsteil", "Quartier", "Quartierteil"}  # place names, not motorway exits, fields or buildings


def search_places(c: httpx.Client, text: str) -> list[dict]:
    """Municipalities and settlements whose name contains ``text``: name, canton, of (the municipality a settlement
    belongs to, None for a municipality itself), kind, e, n (LV95)."""
    data = _get_json(c, f"{API}/api/SearchServer", {"searchText": text, "type": "locations", "limit": SEARCH_MAX,
                                                     "origins": "gg25,gazetteer", "sr": 2056})
    out = []
    for item in data.get("results", []) if isinstance(data, dict) else []:
        a = item.get("attrs", {})
        # "<b>Ingenbohl (SZ)</b>" is a municipality, "<i>Ort</i> <b>Brunnen</b> (SZ) - Ingenbohl" a settlement in one.
        m = PLACE_LABEL_RE.match(" ".join((a.get("label") or "").split()))
        if not m or a.get("y") is None or (m["kind"] or "") not in SETTLEMENTS:
            continue
        name, canton, municipality = m["name"].strip(), m["canton"], a.get("origin") == "gg25"
        if municipality and (own := re.match(r"^(.+) \(([A-Z]{2})\)$", name)):
            name, canton = own[1], own[2]
        if canton:
            out.append({"name": name, "canton": canton, "of": None if municipality else m["of"], "kind": m["kind"] or "",
                        "e": float(a["y"]), "n": float(a["x"])})
    return out


def identify(c: httpx.Client, layers: list[str], e: float, n: float, *, tolerance: int = 0,
             envelope: tuple[float, float, float, float] | None = None, geometry: bool = False) -> list[Feature]:
    """Features of ``layers`` at a point (or in an envelope xmin, ymin, xmax, ymax). Layers that geo.admin.ch does
    not allow to query simply return nothing."""
    params: dict = {"layers": "all:" + ",".join(layers), "sr": 2056, "returnGeometry": str(geometry).lower(),
                    "geometryFormat": "geojson", "lang": "de", "tolerance": tolerance}
    if envelope:
        params |= {"geometryType": "esriGeometryEnvelope", "geometry": ",".join(f"{v:.2f}" for v in envelope)}
    else:
        params |= {"geometryType": "esriGeometryPoint", "geometry": f"{e:.2f},{n:.2f}"}
    if tolerance:  # tolerance is in pixels: it needs a map extent and image size (here 1 px = 1 m)
        params |= {"mapExtent": f"{e - 100:.2f},{n - 100:.2f},{e + 100:.2f},{n + 100:.2f}", "imageDisplay": "200,200,96"}
    data = _get_json(c, f"{API}/api/MapServer/identify", params)
    return [_feature(r) for r in (data.get("results", []) if isinstance(data, dict) else [])]


def find(c: httpx.Client, layer: str, search_field: str, text: str, *, contains: bool = False,
         geometry: bool = False) -> list[Feature]:
    """Features of one layer whose ``search_field`` equals ``text`` (or contains it)."""
    data = _get_json(c, f"{API}/api/MapServer/find", {
        "layer": layer, "searchField": search_field, "searchText": text, "contains": str(contains).lower(),
        "returnGeometry": str(geometry).lower(), "geometryFormat": "geojson", "sr": 2056, "lang": "de"})
    return [_feature(r) for r in (data.get("results", []) if isinstance(data, dict) else [])]


def height(c: httpx.Client, e: float, n: float) -> float | None:
    """Terrain height in metres above sea level (swissALTI3D)."""
    data = _get_json(c, f"{API}/height", {"easting": f"{e:.2f}", "northing": f"{n:.2f}", "sr": 2056})
    try:
        return round(float(data["height"]), 1) if isinstance(data, dict) else None
    except (KeyError, TypeError, ValueError):
        return None


def map_image(c: httpx.Client, layers: list[str], bbox: tuple[float, float, float, float], width: int,
              height_px: int) -> bytes:
    """A PNG from the geo.admin.ch WMS, layers drawn bottom to top. bbox is LV95 xmin, ymin, xmax, ymax."""
    params = {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "FORMAT": "image/png",
              "TRANSPARENT": "false", "LAYERS": ",".join(layers), "STYLES": "", "CRS": "EPSG:2056",
              "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": width, "HEIGHT": height_px, "LANG": "de"}
    try:
        r = c.get(WMS, params=params)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise GeoError(f"wms.geo.admin.ch: {type(exc).__name__}") from exc
    if not r.headers.get("content-type", "").startswith("image/"):
        raise GeoError("wms.geo.admin.ch: Antwort ist kein Bild")
    return r.content
