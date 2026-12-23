"""Privat mode, card "Mein Zuhause": public facts about the home address from geo.admin.ch, the same source and
rules as the address lookup (api/standort.py): only the address leaves the house, nothing from the NAS, and nothing
at all when DOSSRA_OUTBOUND_ENABLED=false.

Each fact is one map layer of the federal geoportal, read with the public "identify" call at the address point.
A layer that answers nothing shows "keine Angabe" (or "keine" for the hazard map, where nothing means no hazard).
To add a fact, add a Layer below. Answers are kept for a day per address.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

GEO_SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"
GEO_IDENTIFY = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify"
MAP_LINK = "https://map.geo.admin.ch/?lang=de&layers={layer}&E={e}&N={n}&zoom=10"
CACHE_SECONDS = 24 * 3600


def _first_number(attrs: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        v = attrs.get(k)
        if isinstance(v, int | float) and not isinstance(v, bool):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v.replace(",", "."))
            except ValueError:
                continue
    return None


def solar(results: list[dict]) -> str | None:
    """BFE roof suitability, class 1 (low) to 5 (excellent); the best roof at the point."""
    classes = [c for c in (_first_number(r.get("attributes", {}), ("klasse",)) for r in results) if c]
    if not classes:
        return None
    return {1: "gering", 2: "mittel", 3: "gut", 4: "sehr gut", 5: "hervorragend"}.get(int(max(classes)))


def radon(results: list[dict]) -> str | None:
    """BAG radon map: probability (%) that a building exceeds the reference value."""
    for r in results:
        p = _first_number(r.get("attributes", {}), ("radonprob", "prob", "wahrscheinlichkeit", "klasse"))
        if p is not None:
            if p < 10:
                return "geringes Risiko"
            return "mittleres Risiko" if p <= 20 else "erhöhtes Risiko"
    return None


def noise(results: list[dict]) -> str | None:
    """BAFU road noise by day, dB(A)."""
    for r in results:
        db = _first_number(r.get("attributes", {}), ("lr_tag", "db", "value", "pixel_value", "dba"))
        if db is not None:
            return f"{round(db)} dB Tag"
    return None


def hazard(results: list[dict]) -> str | None:
    """BAFU hazard map for surface runoff: any area at the point means water can flow there in heavy rain."""
    return "Oberflächenabfluss möglich" if results else "keine"


@dataclass(frozen=True)
class Layer:
    key: str
    label: str
    layer: str
    read: Callable[[list[dict]], str | None]
    source: str
    part: str  # data part it belongs to (geodata/catalog.py)


LAYERS = [
    Layer("solar", "Solarpotenzial Dach", "ch.bfe.solarenergie-eignung-daecher", solar, "BFE, sonnendach.ch", "ch.sonne"),
    Layer("radon", "Radon", "ch.bag.radonkarte", radon, "BAG, Radonkarte", "ch.sonne"),
    Layer("gefahren", "Naturgefahren", "ch.bafu.gefaehrdungskarte-oberflaechenabfluss", hazard,
          "BAFU, Gefährdungskarte Oberflächenabfluss (die kantonale Gefahrenkarte zählt)", "ch.gefahren"),
    Layer("laerm", "Strassenlärm", "ch.bafu.laerm-strassenlaerm_tag", noise, "BAFU, Strassenlärm Tag", "ch.gefahren"),
]

_cache: dict[str, tuple[float, dict]] = {}


def locate(client: httpx.Client, address: str) -> dict | None:
    r = client.get(GEO_SEARCH, params={"searchText": address, "type": "locations", "origins": "address",
                                       "limit": 1, "sr": 2056})
    r.raise_for_status()
    results = r.json().get("results", [])
    if not results:
        return None
    a = results[0].get("attrs", {})
    # SearchServer gives LV95 as y (east) and x (north).
    return {"label": a.get("label", "").replace("<b>", "").replace("</b>", ""), "e": a.get("y"), "n": a.get("x")}


def identify(client: httpx.Client, e: float, n: float, layers: list[Layer]) -> dict[str, list[dict]]:
    r = client.get(GEO_IDENTIFY, params={
        "geometryType": "esriGeometryPoint", "geometry": f"{e},{n}", "sr": 2056, "tolerance": 0,
        "returnGeometry": "false", "lang": "de", "layers": "all:" + ",".join(x.layer for x in layers)})
    r.raise_for_status()
    by_layer: dict[str, list[dict]] = {}
    for item in r.json().get("results", []):
        by_layer.setdefault(item.get("layerBodId", ""), []).append(item)
    return by_layer


def home_facts(address: str, client: httpx.Client | None = None, now: float | None = None,
               enabled: Callable[[str], bool] = lambda key: True) -> dict:
    """The card's facts for an address. Raises httpx.HTTPError when geo.admin.ch does not answer.
    ``enabled`` is ``geodata.checker(s)``: facts of a data part that is off are not asked for."""
    layers = [x for x in LAYERS if enabled(x.part)]
    if not layers:
        return {"address": address, "found": False, "facts": []}
    key = "|".join([address, *(x.key for x in layers)])
    now = time.time() if now is None else now
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    own = client is None
    client = client or httpx.Client(timeout=10)
    try:
        where = locate(client, address)
        if where is None:
            out = {"address": address, "found": False, "facts": []}
        else:
            found = identify(client, where["e"], where["n"], layers)
            facts = []
            for x in layers:
                value = x.read(found.get(x.layer, []))
                facts.append({"key": x.key, "label": x.label, "value": value or "keine Angabe", "source": x.source,
                              "map": MAP_LINK.format(layer=x.layer, e=round(where["e"]), n=round(where["n"]))})
            out = {"address": where["label"] or address, "found": True, "facts": facts}
    finally:
        if own:
            client.close()
    _cache[key] = (now, out)
    return out


def clear_cache() -> None:
    _cache.clear()
