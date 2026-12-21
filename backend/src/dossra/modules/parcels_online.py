"""Looking a parcel up online, for the Grundstücke register (modules/parcels.py).

Sources (access terms checked 2026-12-21, see docs/grundstuecke.md):

- geo.admin.ch API (swisstopo): free, no key, fair use, cite the source. SearchServer finds addresses and parcels,
  identify on ``ch.kantone.cadastralwebmap-farbe`` gives parcel number, E-GRID and outline (cantonal cadastral
  survey), identify/find on ``ch.bfs.gebaeude_wohnungs_register`` gives buildings from the public part (level A) of
  the federal building register GWR, ``ch.are.bauzonen`` the harmonised building zone.
- The canton's ÖREB cadastre (public by law): zone, noise sensitivity level and the official parcel area.

Only what the person typed (an address, a number or a point) leaves the office, never anything from the NAS. No
owner data is asked for. Off when DOSSRA_OUTBOUND_ENABLED=false.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import httpx

from ..geo import geoadmin, oereb
from ..geo.geoadmin import GeoError
from ..search.index import fold
from .parcels import Query, lv95_to_wgs84, same_place

log = logging.getLogger(__name__)

L_PARCEL = "ch.kantone.cadastralwebmap-farbe"
L_GWR = "ch.bfs.gebaeude_wohnungs_register"
L_ZONES = "ch.are.bauzonen"
L_PLACES = "ch.swisstopo.swissboundaries3d-gemeinde-flaeche.fill"
SOURCE = "geo.admin.ch (Kantone: amtliche Vermessung; BFS: GWR)"


class LookupError_(Exception):
    """A lookup that failed in a way worth telling the person (German message)."""


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _int(v: Any) -> int | None:
    try:
        return int(_first(v))
    except (TypeError, ValueError):
        return None


# --- step 1: find a point for what was typed ------------------------------------------------------------------------

def locate(c: httpx.Client, query: Query) -> tuple[float, float] | None:
    """LV95 east/north of the address, parcel, building or E-GRID typed, or None."""
    if query.kind == "coord":
        return query.e, query.n
    if query.kind == "egid":
        for f in geoadmin.find(c, L_GWR, "egid", str(query.egid)):
            a = f.attributes
            if a.get("gkode") and a.get("gkodn"):
                return float(a["gkode"]), float(a["gkodn"])
        return None
    if query.kind == "egrid":
        hits = geoadmin.search_locations(c, query.egrid, origins="parcel", limit=5)
    elif query.number:
        # find_parcels() knew no such parcel, so it can only be a street address ("Lindenstrasse 12"). The search is
        # fuzzy: without this check "Basel 120" would end up at some unrelated house.
        typed = fold(query.text).lower()
        hits = [h for h in geoadmin.search_locations(c, query.text, origins="address", limit=5)
                if fold(h["label"]).lower().startswith(typed)]
    else:
        hits = geoadmin.search_locations(c, query.text, limit=5)
    return (hits[0]["e"], hits[0]["n"]) if hits else None


def find_parcels(query: Query, cantons: list[str] | None = None, client: httpx.Client | None = None) -> tuple[list[dict], bool]:
    """All parcels in Switzerland with the number typed, narrowed by municipality and canton. One request, nothing is
    stored. Returns (parcels, whether geo.admin.ch cut the list off)."""
    c = client or geoadmin.client()
    cantons = cantons or []
    canton = query.canton or (cantons[0] if len(cantons) == 1 else None)
    try:
        hits = geoadmin.search_parcels(c, " ".join(x for x in (query.place, query.number, canton) if x))
    except GeoError as exc:
        raise LookupError_(f"Öffentliche Register nicht erreichbar ({exc}).") from exc
    finally:
        if client is None:
            c.close()
    found = [h for h in hits if h["number"] == query.number and (not cantons or h["canton"] in cantons)
             and query.canton in (None, h["canton"])]
    return found, len(hits) >= geoadmin.SEARCH_MAX and len(found) == len(hits)


def exact(query: Query, found: list[dict]) -> dict | None:
    """The one parcel that is certainly meant ("Ingenbohl 877"), or None when the person has to choose."""
    same = [h for h in found if same_place(h["municipality"], query.place)]
    return same[0] if len(same) == 1 else None


# --- step 2: everything about the parcel under that point ---------------------------------------------------------------

def area(geometry: dict | None) -> int | None:
    """Area in m² of a GeoJSON (Multi)Polygon in LV95, outer ring minus holes."""
    if not geometry:
        return None
    polys = geometry.get("coordinates") or []
    if geometry.get("type") == "Polygon":
        polys = [polys]
    total = 0.0
    for rings in polys:
        for i, ring in enumerate(rings):
            a = abs(sum(x1 * y2 - x2 * y1 for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:], strict=False))) / 2
            total += -a if i else a
    return round(total) if total else None


def _rings(geometry: dict) -> list[list]:
    if geometry.get("type") == "Polygon":
        return [geometry["coordinates"][0]]
    return [p[0] for p in geometry.get("coordinates", [])]


def inside(e: float, n: float, geometry: dict | None) -> bool:
    if not geometry:
        return True
    for ring in _rings(geometry):
        hit = False
        for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:], strict=False):
            if (y1 > n) != (y2 > n) and e < (x2 - x1) * (n - y1) / (y2 - y1) + x1:
                hit = not hit
        if hit:
            return True
    return False


def _bbox(geometry: dict) -> tuple[float, float, float, float]:
    pts = [pt for ring in _rings(geometry) for pt in ring]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _building(a: dict) -> dict:
    street, no = _first(a.get("strname")), _first(a.get("deinr"))
    return {"egid": int(a["egid"]), "address": " ".join(str(x) for x in (street, no) if x) or None,
            "year": _int(a.get("gbauj")), "dwellings": _int(a.get("ganzwhg")),
            "category": str(a["gkat"]) if a.get("gkat") else None,
            "heating": str(a["genh1"]) if a.get("genh1") else None,
            "_place": a.get("ggdename"), "_canton": a.get("gdekt"), "_bfs": _int(a.get("ggdenr")),
            "_e": a.get("gkode"), "_n": a.get("gkodn")}


def parcel_at(c: httpx.Client, e: float, n: float) -> dict | None:
    """The register entry (modules/parcels.upsert format) for the parcel under a point."""
    hits = geoadmin.identify(c, [L_PARCEL], e, n, geometry=True)
    if not hits:
        return None
    a, geom = hits[0].attributes, hits[0].geometry
    egrid = a.get("egris_egrid") or a.get("egrid")
    if not egrid:
        return None
    buildings = []
    if geom:
        for f in geoadmin.identify(c, [L_GWR], e, n, envelope=_bbox(geom)):
            if not f.attributes.get("egid"):
                continue
            b = _building(f.attributes)
            if any(x["egid"] == b["egid"] for x in buildings):
                continue  # the GWR answers one row per entrance (Hausnummer 7, 7a), the register keeps one per building
            if b["_e"] and b["_n"] and not inside(float(b["_e"]), float(b["_n"]), geom):
                continue  # on the neighbouring parcel
            buildings.append(b)
    first = buildings[0] if buildings else {}
    data = {"egrid": egrid, "number": str(a.get("number") or a.get("nummer") or ""),
            "canton": a.get("ak") or a.get("kanton") or first.get("_canton") or "",
            "bfs_nr": _int(a.get("bfsnr")) or first.get("_bfs"),
            "municipality": a.get("gemeinde") or a.get("gemname") or first.get("_place") or "",
            "address": first.get("address"), "area_m2": area(geom), "e": e, "n": n, "source": SOURCE,
            "buildings": [{k: v for k, v in b.items() if not k.startswith("_")} for b in buildings]}
    if not data["municipality"]:
        # The layer has every boundary year since 1850: take today's municipality, not one merged since.
        places = geoadmin.identify(c, [L_PLACES], e, n)
        for f in sorted(places, key=lambda f: not f.attributes.get("is_current_jahr")):
            data["municipality"] = f.attributes.get("gemname") or f.attributes.get("label") or ""
            break
    zones = geoadmin.identify(c, [L_ZONES], e, n)
    if zones:
        data["zone_text"] = zones[0].attributes.get("ch_bez_d") or zones[0].attributes.get("label")
    return data


# --- all parcels on the visible part of the map -------------------------------------------------------------------------

VIEW_MAX_M = 2000  # longest side of the map section; the map asks only when zoomed in this far
VIEW_LIMIT = 200  # geo.admin.ch answers with at most 201 features per query


def _all_in(c: httpx.Client, layer: str, box: tuple[float, float, float, float], *, geometry: bool = False,
            split: bool = True) -> tuple[list[geoadmin.Feature], bool]:
    """All features of a layer in a box, and whether some are missing. A box with more than the service returns (a
    town centre) is asked again in four quarters."""
    found = geoadmin.identify(c, [layer], 0, 0, envelope=box, geometry=geometry)
    if len(found) <= VIEW_LIMIT:
        return found, False
    if not split:
        return found, True
    x1, y1, x2, y2 = box
    xm, ym = (x1 + x2) / 2, (y1 + y2) / 2
    quarters = [_all_in(c, layer, q, geometry=geometry, split=False)
                for q in ((x1, y1, xm, ym), (xm, y1, x2, ym), (x1, ym, xm, y2), (xm, ym, x2, y2))]
    return [f for part, _ in quarters for f in part], any(missing for _, missing in quarters)


def parcels_in(box: tuple[float, float, float, float], client: httpx.Client | None = None) -> dict:
    """Parcels with outline and main building facts in an LV95 box (xmin, ymin, xmax, ymax), for the map. Two calls
    to geo.admin.ch per section (ten in a dense town), nothing is stored. ``truncated``: some are missing."""
    c = client or geoadmin.client()
    try:
        parcels, more_parcels = _all_in(c, L_PARCEL, box, geometry=True)
        gwr, more_buildings = _all_in(c, L_GWR, box)
    except GeoError as exc:
        raise LookupError_(f"Öffentliche Register nicht erreichbar ({exc}).") from exc
    finally:
        if client is None:
            c.close()
    buildings: dict[str, dict[int, dict]] = {}  # E-GRID -> EGID -> building (one row per entrance in the GWR)
    places: dict[int, str] = {}  # BFS number -> municipality
    for f in gwr:
        a = f.attributes
        if not a.get("egid"):
            continue
        b = _building(a)
        if b["_bfs"] and b["_place"]:
            places[b["_bfs"]] = b["_place"]
        if a.get("egrid"):
            buildings.setdefault(a["egrid"], {}).setdefault(b["egid"], b)
    out: dict[str, dict] = {}
    for f in parcels:
        a, egrid = f.attributes, f.attributes.get("egris_egrid")
        if not egrid or not f.geometry:
            continue
        own = list(buildings.get(egrid, {}).values())
        number = str(a.get("number") or "")
        # "SZ0200001372" ends with the municipality's BFS number.
        place = places.get(_int(str(a.get("identnd") or "")[-4:]) or 0)
        years = [b["year"] for b in own if b["year"]]
        out[egrid] = {
            "egrid": egrid, "number": number, "canton": a.get("ak") or "",
            "label": f"{place} {number}" if place else f"Parzelle {number}",
            "address": next((b["address"] for b in own if b["address"]), None), "area_m2": area(f.geometry),
            "year": min(years) if years else None, "buildings": len(own),
            "dwellings": sum(b["dwellings"] or 0 for b in own) or None,
            "outline": [[lv95_to_wgs84(x, y) for x, y, *_ in ring] for ring in _rings(f.geometry)],
        }
    return {"items": list(out.values()), "truncated": more_parcels or more_buildings}


# --- step 3: zone, noise level and official area from the canton's ÖREB cadastre ---------------------------------------

SKIP_THEMES = ("ch.Nutzungsplanung", "ch.Laermempfindlichkeitsstufen")


def oereb_fields(summary: dict) -> dict:
    """Map the Grundstück tab's ÖREB summary (geo/oereb.summarize) onto the register's columns."""
    out: dict[str, Any] = {}
    if summary.get("area"):
        out["area_m2"] = int(summary["area"])
    if summary.get("zone"):
        out["zone"] = summary["zone"]
    if summary.get("zone_label"):
        out["zone_text"] = summary["zone_label"]
    if summary.get("es"):
        out["noise_level"] = f"ES {summary['es']}"
    others = [t.get("summary") or t.get("name") for t in summary.get("themes", [])
              if t.get("affected") and not str(t.get("code", "")).startswith(SKIP_THEMES)]
    out["oereb_note"] = ", ".join(x for x in others[:4] if x) or "keine weitere Einschränkung"
    return out


def lookup(query: Query, client: httpx.Client | None = None, enabled: Callable[[str], bool] = lambda key: True
           ) -> dict | None:
    """Everything public about the parcel the query points at, or None when nothing is found. ``enabled`` is
    ``geodata.checker(s)``: a parcel in a canton that is off or not licensed is not looked up further."""
    c = client or geoadmin.client()
    try:
        point = locate(c, query)
        if not point:
            return None
        data = parcel_at(c, *point)
        if not data:
            return None
        canton = data["canton"]
        if canton and not enabled(f"{canton.lower()}.grundstuecke"):
            raise LookupError_(f"Grundstücke im Kanton {canton} sind ausgeschaltet oder nicht lizenziert "
                               "(System › Module und Lizenz).")
        service = oereb.service_for(c, *point)
        if service:
            try:
                data.update(oereb_fields(oereb.summarize(oereb.extract_json(c, service["base"], data["egrid"]))))
                data["source"] = f"{SOURCE}; ÖREB-Kataster {data['canton']}"
            except GeoError as exc:  # the parcel is still worth keeping without the ÖREB part
                log.info("ÖREB %s: %s", service["base"], exc)
        return data
    except GeoError as exc:
        raise LookupError_(f"Öffentliche Register nicht erreichbar ({exc}).") from exc
    finally:
        if client is None:
            c.close()
