"""Parts with ``mode="site"``: what public maps say about the place of each project (heritage, hazards, ...).

How it works: the job ``daten.fetch`` for a site part finds each project's place (address or EGRID -> LV95
coordinates, through geo.admin.ch), asks the part's source what lies there, and stores one ``data_item`` per hit.
The hits carry the project in ``data`` (``project_id``, ``project_number``); search shows them only to people who may
see that project. Every run replaces the part's hits, so a project that moved or a hit that is gone disappears.

What leaves the office: the project's address (or EGRID) and its coordinates. Never names of files, people or owners.

The place is the address point of the building (or the middle of the parcel for an EGRID). The checks look at a small
square around it (``radius`` metres), not at the whole parcel: a hit means "at or next to the address", and no hit is
not proof that the parcel is free of it. The page and the docs say so.

Sources (terms checked December 2026, see docs/data-modules.md):

- geo.admin.ch REST API (``identify``): free, no key, fair use, cite the federal office of each layer.
- geodienste.ch WMS (``GetFeatureInfo``): the cantons' data, free for most cantons; fair use is 10 requests a minute
  (``GEODIENSTE_PAUSE`` between calls). Some cantons are not offered or restrict commercial use (``*_CANTONS``).

To add a check: write ``check_<name>(client, place, pause) -> list[Entry]``, register it in ``CHECKS`` and give the part
``mode="site"`` in ``catalog.py``. Tests feed recorded answers through ``httpx.MockTransport``.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import httpx
from defusedxml import ElementTree as ET  # the answer comes from outside: no entity tricks

from .fetchers import USER_AGENT, Entry, FetchError

log = logging.getLogger("dossra.geodata")

GEOADMIN = "https://api3.geo.admin.ch/rest/services/api"
GEODIENSTE = "https://geodienste.ch/db/{topic}/deu"
PARCEL_LAYER = "ch.kantone.cadastralwebmap-farbe"
# geodienste.ch fair use: at most 10 WMS requests a minute. We wait this long before each call.
GEODIENSTE_PAUSE = 6.5


@dataclass(frozen=True)
class Place:
    project_id: str
    number: str
    name: str
    e: float
    n: float
    canton: str | None = None

    @property
    def label(self) -> str:
        return f"{self.number} {self.name}".strip()


Pause = Callable[[float], None]
Check = Callable[[httpx.Client, Place, Pause], list[Entry]]


def client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def _json(c: httpx.Client, url: str, params: dict) -> dict:
    try:
        r = c.get(url, params=params)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise FetchError(f"{url.split('/')[2]} nicht erreichbar ({type(exc).__name__}).") from exc
    return data if isinstance(data, dict) else {}


# --- where is the project? -------------------------------------------------------------------------------------------


def locate(c: httpx.Client, *, address: str | None, municipality: str | None, egrid: str | None,
           canton: str | None) -> tuple[float, float, str | None] | None:
    """(E, N, canton) in LV95 for a project, or None when geo.admin.ch finds nothing. EGRID first (exact)."""
    if egrid and egrid.strip():
        data = _json(c, f"{GEOADMIN}/MapServer/find", {
            "layer": PARCEL_LAYER, "searchField": "egris_egrid", "searchText": egrid.strip().replace(" ", "").upper(),
            "returnGeometry": "true", "geometryFormat": "geojson", "sr": 2056})
        for r in data.get("results") or []:
            bbox = r.get("bbox") or (r.get("geometry") or {}).get("bbox")
            if bbox and len(bbox) >= 4:
                kt = (r.get("properties") or r.get("attributes") or {}).get("ak")
                return (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2, canton or kt
    if not address or not address.strip():
        return None
    text = ", ".join(x.strip() for x in (address, municipality) if x and x.strip())
    data = _json(c, f"{GEOADMIN}/SearchServer", {"searchText": text, "type": "locations", "origins": "address",
                                                 "limit": 1, "sr": 2056})
    for r in data.get("results") or []:
        a = r.get("attrs") or {}
        if a.get("x") is None or a.get("y") is None:
            continue
        # The search server names LV95 easting "y" and northing "x"; "detail" ends with "... ch sz".
        found = (a.get("detail") or "").split()
        kt = found[-1].upper() if len(found) >= 2 and found[-2] == "ch" and len(found[-1]) == 2 else None
        return float(a["y"]), float(a["x"]), canton or kt
    return None


# --- the two kinds of source -----------------------------------------------------------------------------------------


def identify(c: httpx.Client, layers: list[str], place: Place, radius: float) -> list[dict]:
    """geo.admin.ch features of ``layers`` in a square of ``radius`` metres around the place. An envelope, not a
    point: some layers (ISOS) answer nothing for a point inside them."""
    e, n = place.e, place.n
    box = f"{e - radius:.1f},{n - radius:.1f},{e + radius:.1f},{n + radius:.1f}"
    data = _json(c, f"{GEOADMIN}/MapServer/identify", {
        "geometryType": "esriGeometryEnvelope", "geometry": box, "imageDisplay": "200,200,96",
        "mapExtent": f"{e - 100:.1f},{n - 100:.1f},{e + 100:.1f},{n + 100:.1f}", "tolerance": 0,
        "layers": "all:" + ",".join(layers), "sr": 2056, "returnGeometry": "false", "lang": "de"})
    return [r for r in data.get("results") or [] if isinstance(r, dict)]


def feature_info(c: httpx.Client, topic: str, layers: list[str], place: Place, pause: Pause) -> list[tuple[str, dict]]:
    """geodienste.ch WMS GetFeatureInfo at the place: (layer, attributes) per feature. The map is 101 m wide at
    1 m per pixel, so the server's few pixels of tolerance are a few metres."""
    pause(GEODIENSTE_PAUSE)
    e, n = place.e, place.n
    names = ",".join(layers)
    params = {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetFeatureInfo", "LAYERS": names,
              "QUERY_LAYERS": names, "STYLES": "", "CRS": "EPSG:2056",
              "BBOX": f"{e - 50:.1f},{n - 50:.1f},{e + 50:.1f},{n + 50:.1f}", "WIDTH": 101, "HEIGHT": 101,
              "I": 50, "J": 50, "INFO_FORMAT": "application/vnd.ogc.gml", "FEATURE_COUNT": 20}
    url = GEODIENSTE.format(topic=topic)
    try:
        r = c.get(url, params=params)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise FetchError(f"geodienste.ch nicht erreichbar ({type(exc).__name__}).") from exc
    return parse_gml(r.content)


def parse_gml(body: bytes) -> list[tuple[str, dict]]:
    """MapServer's GML answer: <x_layer><x_feature><Field>value</Field>...</x_feature></x_layer>."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise FetchError("geodienste.ch: Antwort ist kein GML.") from exc
    out: list[tuple[str, dict]] = []
    for layer in root:
        if not layer.tag.endswith("_layer"):
            continue
        name = layer.tag[: -len("_layer")]
        for feature in layer:
            if not feature.tag.endswith("_feature"):
                continue
            attrs = {child.tag: (child.text or "").strip() for child in feature
                     if not child.tag.startswith("{") and len(child) == 0}
            out.append((name, attrs))
    return out


def wfs_features(c: httpx.Client, url: str, types: str, place: Place, radius: float, source: str,
                 params: dict | None = None) -> list[tuple[str, dict]]:
    """A canton's own WFS: (type, attributes) of the features in the square around the place. ``types`` is one name
    or several with commas (not every server takes several). Geometry is left out."""
    e, n = place.e, place.n
    query = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": types, "COUNT": 50,
             "BBOX": f"{e - radius:.1f},{n - radius:.1f},{e + radius:.1f},{n + radius:.1f},"
                     "urn:ogc:def:crs:EPSG::2056", **(params or {})}
    try:
        r = c.get(url, params=query)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except (httpx.HTTPError, ET.ParseError) as exc:
        raise FetchError(f"{source} nicht erreichbar ({type(exc).__name__}).") from exc
    if _local(root.tag) != "FeatureCollection":  # an ExceptionReport, sent with status 200
        raise FetchError(f"{source}: Abfrage abgelehnt.")
    names = {t.split(":")[-1] for t in types.split(",")}
    return [(_local(x.tag), {_local(a.tag): (a.text or "").strip() for a in x if len(a) == 0})
            for x in root.iter() if _local(x.tag) in names]


def _local(tag: str) -> str:
    """"{http://…}name" -> "name"""
    return tag.rsplit("}", 1)[-1]


def _entry(place: Place, key: str, title: str, *, kind: str, summary: str | None = None, url: str | None = None,
           data: dict | None = None) -> Entry:
    return Entry(external_id=f"{place.project_id}:{key}"[:200], title=title, summary=summary, kind=kind,
                 place=f"Projekt {place.label}", canton=place.canton, url=url,
                 data={"project_id": place.project_id, "project_number": place.number, **(data or {})})


# --- checks, one per part --------------------------------------------------------------------------------------------

INVENTORY_LAYERS = {
    "ch.bak.bundesinventar-schuetzenswerte-ortsbilder": "ISOS",
    "ch.babs.kulturgueter": "KGS",
    "ch.astra.ivs-nat": "IVS",
    "ch.bafu.bundesinventare-bln": "BLN",
    "ch.bak.schutzgebiete-unesco_weltkulturerbe": "UNESCO",
}
INVENTORY_RADIUS = 30.0
KGS_CATEGORY = {"A": "Objekt von nationaler Bedeutung", "B": "Objekt von regionaler Bedeutung"}


def check_inventare(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Federal inventories at or next to the address: ISOS sites, KGS objects (A/B), IVS routes, BLN landscapes,
    UNESCO world heritage. Only names, numbers and categories are kept (no photographers, no pictures)."""
    out: list[Entry] = []
    for r in identify(c, list(INVENTORY_LAYERS), place, INVENTORY_RADIUS):
        layer = r.get("layerBodId") or ""
        kind = INVENTORY_LAYERS.get(layer)
        a = r.get("attributes") or r.get("properties") or {}
        fid = str(r.get("featureId") or r.get("id") or "")
        if not kind or not fid:
            continue
        if kind == "ISOS":
            name = a.get("name") or "Ortsbild"
            part = f", Teil {a['teil_name']}" if a.get("teil_name") else ""
            out.append(_entry(place, f"isos:{fid}", f"ISOS: {name}{part}", kind="Ortsbild (ISOS)",
                              summary=" · ".join(x for x in (a.get("siedlungskategorie"),
                                                             "Bundesinventar der schützenswerten Ortsbilder") if x),
                              url=a.get("url"), data={"layer": layer, "nummer": a.get("nummer")}))
        elif kind == "KGS":
            cat = str(a.get("kgs_kategorie") or "")[:1]
            out.append(_entry(place, f"kgs:{fid}", f"KGS: {a.get('beschreibung') or 'Kulturgut'}", kind="Kulturgut (KGS)",
                              summary=" · ".join(x for x in (KGS_CATEGORY.get(cat), a.get("adresse_list"),
                                                             a.get("gemeinde")) if x and x != "Ohne Adresse"),
                              url=f"https://map.geo.admin.ch/?lang=de&layers={layer}&E={place.e:.0f}&N={place.n:.0f}&zoom=10",
                              data={"layer": layer, "kgs_nr": a.get("kgs_nr"), "kategorie": a.get("kgs_kategorie")}))
        else:
            label = a.get("label") or a.get("name") or a.get("bln_name") or a.get("ivs_slaname") or kind
            out.append(_entry(place, f"{kind.lower()}:{fid}", f"{kind}: {label}", kind=f"Inventar ({kind})",
                              url=f"https://map.geo.admin.ch/?lang=de&layers={layer}&E={place.e:.0f}&N={place.n:.0f}&zoom=10",
                              data={"layer": layer}))
    return out


# Cantons whose data on geodienste.ch we may not use or that have none yet (terms checked 21.12.2026,
# docs/data-modules.md). UR and FL: commercial use of hazard maps only with permission. "Im Aufbau": no data.
HAZARD_SKIP = {"UR", "FL", "BS"}
ZONING_SKIP = {"ZH", "GL", "TI", "FL"}
LEVEL = {"nicht_gefaehrdet": "nicht gefährdet", "gering": "geringe Gefährdung", "mittel": "mittlere Gefährdung",
         "erheblich": "erhebliche Gefährdung", "restgefaehrdung": "Restgefährdung"}
LEVEL_ORDER = ["nicht_gefaehrdet", "restgefaehrdung", "gering", "mittel", "erheblich"]
PROCESSES = ("Wasser", "Rutschung", "Sturz", "Lawine")


def _canton_ok(place: Place, skip: set[str], what: str) -> bool:
    if not place.canton:
        log.warning("Projekt %s: Kanton unbekannt, %s nicht abgefragt.", place.number, what)
        return False
    return place.canton.upper() not in skip


def check_gefahren(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """The canton's hazard map (synoptic: the highest level of water, landslide, rockfall, avalanche) at the
    address, and the seismic ground class (BAFU, SIA 261) where it is mapped."""
    out: list[Entry] = []
    if _canton_ok(place, HAZARD_SKIP, "Gefahrenkarte"):
        worst: dict | None = None
        for _layer, a in feature_info(c, "gefahrenkarten_v1_3_0", ["synoptisches_gefahrengebiet"], place, pause):
            level = a.get("Maximale_Gefahrenstufe", "")
            if level in LEVEL_ORDER and (worst is None or LEVEL_ORDER.index(level) >
                                         LEVEL_ORDER.index(worst["Maximale_Gefahrenstufe"])):
                worst = a
        if worst:
            level = worst["Maximale_Gefahrenstufe"]
            by = [f"{p}: {LEVEL.get(worst.get(p, ''), worst.get(p))}" for p in PROCESSES
                  if worst.get(p) and worst.get(p) != "nicht_gefaehrdet"]
            out.append(_entry(place, "gefahrenkarte", f"Gefahrenkarte: {LEVEL[level]}", kind="Naturgefahren",
                              summary=" · ".join([*by, f"Kanton {worst.get('Kanton') or place.canton}"]),
                              url="https://www.geodienste.ch/services/gefahrenkarten",
                              data={"stufe": level, **{p.lower(): worst.get(p) for p in PROCESSES}}))
    classes = sorted({(a.get("bgk"), a.get("referenz")) for r in identify(c, ["ch.bafu.gefahren-baugrundklassen"],
                                                                           place, 10.0)
                      for a in [r.get("attributes") or r.get("properties") or {}] if a.get("bgk")})
    for bgk, ref in classes:
        out.append(_entry(place, f"baugrund:{bgk}", f"Baugrundklasse {bgk}", kind="Erdbeben",
                          summary=" · ".join(x for x in ("Seismische Baugrundklasse", (ref or "").replace(":", " "))
                                             if x),
                          url=f"https://map.geo.admin.ch/?lang=de&layers=ch.bafu.gefahren-baugrundklassen"
                              f"&E={place.e:.0f}&N={place.n:.0f}&zoom=10",
                          data={"bgk": bgk, "referenz": ref}))
    return out


KBS_FEDERAL = {
    "ch.bav.kataster-belasteter-standorte-oev": "öffentlicher Verkehr (BAV)",
    "ch.vbs.kataster-belasteter-standorte-militaer": "Militär (VBS)",
    "ch.bazl.kataster-belasteter-standorte-zivilflugplaetze": "zivile Flugplätze (BAZL)",
}


def check_altlasten(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Contaminated sites at the address: the canton's register (geodienste.ch) and the federal registers of public
    transport, army and civil airfields (geo.admin.ch). Number, type, status and the official extract only."""
    out: list[Entry] = []
    if _canton_ok(place, set(), "Kataster der belasteten Standorte"):
        layers = ["belastete_standorte_flaechen", "belastete_standorte_punkte"]
        for _layer, a in feature_info(c, "kataster_belasteter_standorte_v1_5_0", layers, place, pause):
            nr = a.get("Katasternummer") or "?"
            out.append(_entry(place, f"kbs:{a.get('Kanton') or place.canton}:{nr}",
                              f"Belasteter Standort {nr}: {a.get('Standorttyp') or 'Standort'}", kind="Altlasten",
                              summary=" · ".join(x for x in (a.get("Statusaltlv"), a.get("Katastername")) if x),
                              url=a.get("url_KbS_Auszug") or a.get("url_Kataster") or None,
                              data={"katasternummer": nr, "status": a.get("Statusaltlv"),
                                    "kanton": a.get("Kanton") or place.canton}))
    for r in identify(c, list(KBS_FEDERAL), place, 30.0):
        a = r.get("attributes") or r.get("properties") or {}
        nr = a.get("katasternummer") or str(r.get("featureId") or "")
        out.append(_entry(place, f"kbs:bund:{nr}",
                          f"Belasteter Standort {nr}: {a.get('standorttyp_de') or 'Standort'}", kind="Altlasten",
                          summary=" · ".join(x for x in (a.get("statusaltlv_de"),
                                                         f"Kataster {KBS_FEDERAL.get(r.get('layerBodId') or '', '')}")
                                             if x),
                          url=a.get("url_de") or None,
                          data={"katasternummer": nr, "status": a.get("statusaltlv_de"), "layer": r.get("layerBodId")}))
    return out


def check_nutzungsplanung(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Zoning at the address from the canton's harmonised zoning plan (geodienste.ch): base zone and overlays such
    as Gestaltungspläne, Gefahrenzonen or Kernzonen rules. Binding is the ÖREB extract (Grundstück tab)."""
    if not _canton_ok(place, ZONING_SKIP, "Nutzungsplanung"):
        return []
    layers = ["grundnutzung", "ueberlagernde_nutzungsplaninhalte_flaechenbezogene_festlegungen"]
    out: list[Entry] = []
    for layer, a in feature_info(c, "npl_nutzungsplanung_v1_2_0", layers, place, pause):
        name = a.get("Bezeichnung_Typ_kommunal") or a.get("Bezeichnung_Typ_kantonal") or "Zone"
        code = a.get("Code_Typ_kommunal") or a.get("Code_Typ_kantonal") or name
        base = layer == "grundnutzung"
        status = {"inKraft": "in Kraft", "laufendeAenderung": "laufende Änderung"}.get(a.get("Rechtsstatus", ""),
                                                                                        a.get("Rechtsstatus"))
        out.append(_entry(place, f"npl:{code}", f"{'Zone' if base else 'Überlagerung'}: {name}",
                          kind="Grundnutzung" if base else "Überlagerung",
                          summary=" · ".join(x for x in (a.get("Bezeichnung_Hauptnutzung"), a.get("Bemerkungen"),
                                                         status, f"Kanton {a.get('Kanton') or place.canton}") if x),
                          url="https://www.geodienste.ch/services/npl_nutzungsplanung",
                          data={"code": code, "hauptnutzung": a.get("Code_Hauptnutzung"),
                                "rechtsstatus": a.get("Rechtsstatus")}))
    return out


RAIL_NOISE = ["ch.bav.laermbelastung-eisenbahn_effektive_immissionen_tag",
              "ch.bav.laermbelastung-eisenbahn_effektive_immissionen_nacht"]


def check_bahnlaerm(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Rail noise at façade points within 30 m of the address (BAV noise register): the highest day and night
    level and the sensitivity level. Road noise cannot be asked per point (map only)."""
    day: list[float] = []
    night: list[float] = []
    es: set[str] = set()
    points: set[str] = set()
    for r in identify(c, RAIL_NOISE, place, 30.0):
        a = r.get("attributes") or r.get("properties") or {}
        points.add(str(r.get("featureId")))
        if isinstance(a.get("lr_day"), int | float):
            day.append(float(a["lr_day"]))
        if isinstance(a.get("lr_night"), int | float):
            night.append(float(a["lr_night"]))
        if a.get("de_es"):
            es.add(a["de_es"])
    if not day and not night:
        return []
    levels = [f"bis {max(day):.1f} dB(A) Tag" if day else None, f"{max(night):.1f} dB(A) Nacht" if night else None]
    title = "Bahnlärm: " + ", ".join(x for x in levels if x)
    return [_entry(place, "bahnlaerm", title, kind="Lärm",
                   summary=" · ".join(x for x in (f"Empfindlichkeitsstufe {', '.join(sorted(es))}" if es else None,
                                                  f"{len(points)} Fassadenpunkte im Umkreis von 30 m", "BAV") if x),
                   url=f"https://map.geo.admin.ch/?lang=de&layers={RAIL_NOISE[0]}&E={place.e:.0f}&N={place.n:.0f}"
                       f"&zoom=10",
                   data={"lr_tag": max(day) if day else None, "lr_nacht": max(night) if night else None,
                         "es": sorted(es)})]


# --- checks of one canton (parts "<canton>.…"): they skip places in other cantons -------------------------------------

# What each canton has on geodienste.ch for the Umwelt check, with terms that allow our use (docs/data-modules.md).
# Topic -> layers. To add a canton: check its terms, then list the topics that are "Frei erhältlich" (WMS).
WATER_ZONES = "planerischer_gewaesserschutz_v1_2_0"
WATER_SPACE = "gewaesserraum_v1_1_0"
FOREST_LINES = "npl_waldabstandslinien_v1_2_0"
PLANNING_ZONES = "planungszonen_v1_1_0"
UMWELT_TOPICS: dict[str, tuple[str, ...]] = {
    "SZ": (WATER_ZONES, WATER_SPACE, FOREST_LINES, PLANNING_ZONES),
    "UR": (WATER_ZONES, FOREST_LINES, PLANNING_ZONES),
    "LU": (WATER_ZONES, PLANNING_ZONES),
    "OW": (WATER_ZONES, WATER_SPACE, FOREST_LINES, PLANNING_ZONES),
    "NW": (WATER_ZONES, WATER_SPACE, FOREST_LINES, PLANNING_ZONES),
    "ZH": (WATER_ZONES, WATER_SPACE, FOREST_LINES, PLANNING_ZONES),
    "AG": (WATER_ZONES, WATER_SPACE, PLANNING_ZONES),
    "GL": (WATER_ZONES, WATER_SPACE, FOREST_LINES),
    "ZG": (WATER_ZONES, WATER_SPACE, FOREST_LINES, PLANNING_ZONES),
    "GR": (WATER_ZONES, FOREST_LINES, PLANNING_ZONES),
}
_UMWELT_KIND = {WATER_ZONES: "Gewässerschutz", WATER_SPACE: "Gewässerraum", FOREST_LINES: "Waldabstand",
                PLANNING_ZONES: "Planungszone"}
LEGAL_STATUS = {"inKraft": "in Kraft", "In Kraft": "in Kraft", "laufendeAenderung": "laufende Änderung"}


def _umwelt_title(topic: str, layer: str, a: dict) -> str:
    if topic == WATER_ZONES:
        return a.get("Typ") or "Gewässerschutz"
    if topic == WATER_SPACE:
        name = "Verzicht auf Gewässerraum" if layer.startswith("verzichtsflaechen") else "Gewässerraum"
        return f"{name}: {a['Gewaessername']}" if a.get("Gewaessername") else name
    if topic == FOREST_LINES:
        return a.get("Bezeichnung") or "Waldabstandslinie"
    name = a.get("Bezeichnung_Typ") or a.get("Bemerkung") or "Planungszone"
    return name if "planungszone" in name.lower() else f"Planungszone: {name}"


def _swiss_date(value: str | None) -> str | None:
    """2027-11-08 -> 08.11.2027"""
    return ".".join(reversed(value[:10].split("-"))) if value else None


def check_umwelt(c: httpx.Client, place: Place, pause: Pause, canton: str) -> list[Entry]:
    """Water protection, water space (Gewässerraum), forest distance lines and planning zones at the address, from
    the canton's data on geodienste.ch."""
    if (place.canton or "").upper() != canton:
        return []
    out: dict[str, Entry] = {}
    for topic in UMWELT_TOPICS[canton]:
        service = topic.rsplit("_v", 1)[0]
        for layer, a in feature_info(c, topic, ["daten"], place, pause):
            title = _umwelt_title(topic, layer, a)
            status = a.get("Rechtsstatus", "")
            until = _swiss_date(a.get("Publiziert_bis"))
            key = f"{service}:{title}"
            out[key] = _entry(place, key, title, kind=_UMWELT_KIND[topic],
                              summary=" · ".join(x for x in (LEGAL_STATUS.get(status, status),
                                                             until and f"bis {until}", f"Kanton {canton}") if x),
                              url=f"https://www.geodienste.ch/services/{service}", data={"rechtsstatus": status})
    return list(out.values())


# Geoportal SZ (WFS). Open data licence of the canton (5.12.2018): free, also commercial, with source.
SZ_WFS = "https://map.geo.sz.ch/mapserv_proxy"
SZ_INVENTORY = "ch.sz.a133a.kantonales_schutzinventar"
SZ_ARCHAEOLOGY = "ch.sz.a152a.archaeologische_fundstellen.flaeche"
SZ_SHEET = re.compile(r"https://data\.geo\.sz\.ch/[^\s\"'<>]+/([\w.-]+)\.pdf")


def check_denkmal_sz(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """The canton's inventory of protected buildings (KSI) and archaeological sites within 30 m of the address."""
    if (place.canton or "").upper() != "SZ":
        return []
    out: list[Entry] = []
    for layer, a in wfs_features(c, SZ_WFS, f"ms:{SZ_INVENTORY},ms:{SZ_ARCHAEOLOGY}", place, INVENTORY_RADIUS,
                                 "Geoportal Schwyz", {"ogcserver": "source for image/png"}):
        sheet = SZ_SHEET.search(a.get("ksi_link", ""))
        if layer == SZ_INVENTORY and sheet:
            number = sheet.group(1)
            out.append(_entry(place, f"ksi:{number}", f"Kantonales Schutzinventar Nr. {number}",
                              kind="Denkmal (Kanton)", summary="Inventar geschützter Bauten, Kanton Schwyz",
                              url=sheet.group(0), data={"nummer": number}))
        elif layer == SZ_ARCHAEOLOGY and not any(x.title == "Archäologische Fundstelle" for x in out):
            out.append(_entry(place, "archaeologie", "Archäologische Fundstelle", kind="Archäologie (Kanton)",
                              summary="Gebiet mit archäologischen Fundstellen, Kanton Schwyz",
                              url="https://map.geo.sz.ch/"))
    return out


# GIS Uri (WFS, one type per request). Open government data, also commercial; source "Lisag AG" (terms of June 2024).
UR_WFS = "https://geo.ur.ch/wfs"
UR_INVENTORY = "raumplanung:ur063_kantonales_inventar_kultur_denkmal_"  # + punkte, linien, flaechen
UR_ARCHAEOLOGY = "weitere:archaeologische_funderwartungsgebiete"


def check_denkmal_ur(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """The canton's inventory of culture and monuments, and areas where archaeological finds are expected."""
    if (place.canton or "").upper() != "UR":
        return []
    out: dict[str, Entry] = {}
    for shape in ("punkte", "linien", "flaechen"):
        for _layer, a in wfs_features(c, UR_WFS, UR_INVENTORY + shape, place, INVENTORY_RADIUS, "GIS Uri"):
            number = a.get("objektnummer") or "?"
            meaning = a.get("bedeutung")
            status = a.get("inventar_status", "")
            out[number] = _entry(place, f"inventar:{number}", a.get("name") or f"Schutzinventar Uri Nr. {number}",
                                 kind="Denkmal (Kanton)",
                                 summary=" · ".join(x for x in (f"Schutzinventar Uri Nr. {number}",
                                                                meaning and f"Bedeutung {meaning.lower()}",
                                                                LEGAL_STATUS.get(status, status)) if x),
                                 url=a.get("datenblatt") or "https://geo.ur.ch/", data={"nummer": number})
    for _layer, a in wfs_features(c, UR_WFS, UR_ARCHAEOLOGY, place, INVENTORY_RADIUS, "GIS Uri"):
        number = a.get("inventarnr") or a.get("name") or "?"
        out[f"arch:{number}"] = _entry(place, f"archaeologie:{number}",
                                       f"Archäologisches Funderwartungsgebiet: {a.get('name') or number}",
                                       kind="Archäologie (Kanton)", summary="Kanton Uri", url="https://geo.ur.ch/")
    return list(out.values())


# Geoportal Luzern (ArcGIS REST). Open data, also commercial, source "© rawi Kanton Luzern".
LU_REST = "https://public.geo.lu.ch/ogd/rest/services/managed/{service}/MapServer/identify"
LU_INVENTORY = "BILUKDVX_COL_V4_MP"  # Denkmalverzeichnis: layers 6, 8, 16, 17; Bauinventar: 10 to 13 (13 = groups)
LU_ARCHAEOLOGY = "ARCHFSTL_DS_V1_MP"


def _identify_lu(c: httpx.Client, service: str, layers: str, place: Place) -> list[tuple[str, dict]]:
    """(layer name, attributes) within ``INVENTORY_RADIUS``: the map is 101 m wide at 1 m per pixel."""
    e, n = place.e, place.n
    params = {"geometry": f"{e:.1f},{n:.1f}", "geometryType": "esriGeometryPoint", "sr": 2056,
              "tolerance": int(INVENTORY_RADIUS), "mapExtent": f"{e - 50:.1f},{n - 50:.1f},{e + 50:.1f},{n + 50:.1f}",
              "imageDisplay": "101,101,96", "returnGeometry": "false", "layers": f"all:{layers}", "f": "json"}
    try:
        r = c.get(LU_REST.format(service=service), params=params)
        r.raise_for_status()
        return [(x["layerName"], {k: v for k, v in x["attributes"].items() if v != "Null"})
                for x in r.json()["results"]]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise FetchError(f"Geoportal Luzern nicht erreichbar ({type(exc).__name__}).") from exc


def check_denkmal_lu(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """The canton's list of protected monuments and its building inventory (one hit per object, also when it is in
    both), and archaeological sites."""
    if (place.canton or "").upper() != "LU":
        return []
    protected: set[str] = set()
    objects: dict[str, dict] = {}
    for layer, a in _identify_lu(c, LU_INVENTORY, "6,8,10,11,12,13,16,17", place):
        key = (a.get("DA-Bank Objekt-ID") or f"{layer}:{a.get('OBJECTID')}").strip("{}")
        if layer.startswith("Kantonales Denkmalverzeichnis"):
            protected.add(key)
        objects[key] = {**objects.get(key, {}), **a, **({"gruppe": True} if "Baugruppen" in layer else {})}
    out: list[Entry] = []
    for key, a in objects.items():
        name = a.get("Objektname") or a.get("Baugruppenname")
        group = "Baugruppe" if a.get("gruppe") else None
        out.append(_entry(place, f"denkmal:{key}", name or group or "Objekt im Bauinventar", kind="Denkmal (Kanton)",
                          summary=" · ".join(x for x in (
                              "im Denkmalverzeichnis" if key in protected else None,
                              f"Bauinventar: {a['Bewertung']}" if a.get("Bewertung") else group,
                              (a.get("Baugattung") or "").split(" ([")[0], "Kanton Luzern") if x),
                          url="https://geoportal.lu.ch/", data={"objekt_id": key, "geschuetzt": key in protected}))
    for _layer, a in _identify_lu(c, LU_ARCHAEOLOGY, "0", place):
        number = a.get("ID-Fundstellen") or "?"
        out.append(_entry(place, f"archaeologie:{number}", f"Archäologische Fundstelle Nr. {number}",
                          kind="Archäologie (Kanton)", summary="Fundstelleninventar, Kanton Luzern",
                          url="https://geoportal.lu.ch/", data={"nummer": number}))
    return out


# GIS-ZH (WFS "OGD ZH"). Open geodata, free use.
ZH_WFS = "https://maps.zh.ch/wfs/OGDZHWFS"
ZH_MONUMENTS = "ogd-0368_giszhpub_arv_kaz_denkmalschutzobjekte_p"
ZH_ARCHAEOLOGY = "ogd-0087_arv_kaz_archzonen_f"


def check_denkmal_zh(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Protected monuments (points) and archaeological zones of the canton."""
    if (place.canton or "").upper() != "ZH":
        return []
    out: list[Entry] = []
    for layer, a in wfs_features(c, ZH_WFS, f"ms:{ZH_MONUMENTS},ms:{ZH_ARCHAEOLOGY}", place, INVENTORY_RADIUS,
                                 "GIS-ZH"):
        if layer == ZH_MONUMENTS:
            number = a.get("odb_id") or "?"
            sheet = a.get("inventarblatt", "")
            out.append(_entry(place, f"denkmal:{number}", a.get("objekt") or f"Denkmalschutzobjekt Nr. {number}",
                              kind="Denkmal (Kanton)",
                              summary=" · ".join(x for x in (a.get("strasse"), a.get("baujahr"),
                                                             a.get("einstufung") and f"Einstufung {a['einstufung']}",
                                                             "Kanton Zürich") if x),
                              url=sheet if sheet.startswith("https://") else "https://maps.zh.ch/?topic=ArchDenkmalZH",
                              data={"nummer": number, "einstufung": a.get("einstufung")}))
        else:
            zone = a.get("ag_suchbegriff") or a.get("zonen_nr") or "?"
            out.append(_entry(place, f"archaeologie:{zone}", f"Archäologische Zone {zone}",
                              kind="Archäologie (Kanton)", summary=f"{a.get('name') or ''} · Kanton Zürich".strip(" ·"),
                              url="https://maps.zh.ch/?topic=ArchDenkmalZH", data={"nummer": zone}))
    return out


# Geoportal Glarus (WFS 1.1.0, other parameter names). Open data, also commercial, with source.
GL_WFS = "https://wfs.geo.gl.ch/"
GL_ARCHAEOLOGY = "ch.gl.society.archaeologischezonen"
GL_TYPES = f"ch.gl.society.denkmalschutzobjekte_punkte,ch.gl.society.denkmalschutzobjekte_flaechen,{GL_ARCHAEOLOGY}"


def check_denkmal_gl(c: httpx.Client, place: Place, pause: Pause) -> list[Entry]:
    """Monuments (points and areas) and archaeological zones of the canton."""
    if (place.canton or "").upper() != "GL":
        return []
    out: dict[str, Entry] = {}
    for layer, a in wfs_features(c, GL_WFS, GL_TYPES, place, INVENTORY_RADIUS, "Geoportal Glarus",
                                 {"VERSION": "1.1.0", "TYPENAME": GL_TYPES, "MAXFEATURES": 50}):
        if layer == GL_ARCHAEOLOGY:
            key = f"archaeologie:{a.get('id') or '?'}"
            out[key] = _entry(place, key, "Archäologische Zone", kind="Archäologie (Kanton)", summary="Kanton Glarus",
                              url="https://map.geo.gl.ch/")
            continue
        key = f"denkmal:{a.get('t_ili_tid') or a.get('bezeichnung') or '?'}"
        listed = "im Verzeichnis" if a.get("verzeichnis") else "im Inventar" if a.get("inventar") else None
        out[key] = _entry(place, key, a.get("bezeichnung") or "Denkmalschutzobjekt", kind="Denkmal (Kanton)",
                          summary=" · ".join(x for x in (a.get("strasse_hausnummer"), a.get("ort"),
                                                         a.get("kategorie_denkmalschutz"), listed, "Kanton Glarus")
                                             if x),
                          url="https://map.geo.gl.ch/")
    return list(out.values())


CHECKS: dict[str, Check] = {
    "ch.inventare": check_inventare,
    "ch.gefahren": check_gefahren,
    "ch.altlasten": check_altlasten,
    "ch.nutzungsplanung": check_nutzungsplanung,
    "ch.laerm": check_bahnlaerm,
    "sz.denkmal": check_denkmal_sz,
    "ur.denkmal": check_denkmal_ur,
    "lu.denkmal": check_denkmal_lu,
    "zh.denkmal": check_denkmal_zh,
    "gl.denkmal": check_denkmal_gl,
    **{f"{kt.lower()}.umwelt": partial(check_umwelt, canton=kt) for kt in UMWELT_TOPICS},
}

# What a check leaves out in some cantons (terms or no data yet). No hit there does not mean "nothing found".
NOT_READ: dict[str, tuple[set[str], str]] = {
    "ch.gefahren": (HAZARD_SKIP, "Die Gefahrenkarte"),
    "ch.nutzungsplanung": (ZONING_SKIP, "Die Nutzungsplanung"),
}


def not_read(key: str, canton: str) -> str | None:
    """The sentence that says what the check ``key`` does not read in this canton, or None."""
    cantons, what = NOT_READ.get(key, (set(), ""))
    return f"{what} des Kantons {canton} liest Dossra nicht." if canton in cantons else None


# Shown under a part's result group in search.
_ADDRESS = "Geprüft wird die Adresse des Projekts, nicht die ganze Parzelle. Hilfsmittel für die Recherche, keine Prüfung."
NOTES: dict[str, str] = {
    "ch.inventare": f"{_ADDRESS} Quelle: BAK, BABS, ASTRA, BAFU über geo.admin.ch.",
    "ch.gefahren": f"{_ADDRESS} Quelle: Gefahrenkarten der Kantone über geodienste.ch; Baugrundklassen BAFU über "
                   "geo.admin.ch. Massgebend sind die Gefahrenzonen im Zonenplan.",
    "ch.altlasten": f"{_ADDRESS} Quelle: Kataster der belasteten Standorte der Kantone über geodienste.ch; BAV, VBS, "
                    "BAZL über geo.admin.ch.",
    "ch.nutzungsplanung": f"{_ADDRESS} Quelle: Nutzungsplanung der Kantone über geodienste.ch. Massgebend ist der "
                          "ÖREB-Auszug.",
    "ch.laerm": f"{_ADDRESS} Quelle: Lärmbelastungskataster Eisenbahn, BAV, über geo.admin.ch. Strassenlärm nur auf der "
                "Karte.",
    "sz.denkmal": f"{_ADDRESS} Quelle: Geoportal Kanton Schwyz.",
    "ur.denkmal": f"{_ADDRESS} Quelle: Lisag AG, GIS Uri.",
    "lu.denkmal": f"{_ADDRESS} Quelle: © rawi Kanton Luzern.",
    "zh.denkmal": f"{_ADDRESS} Quelle: GIS-ZH, Kanton Zürich.",
    "gl.denkmal": f"{_ADDRESS} Quelle: Kanton Glarus.",
    **{f"{kt.lower()}.umwelt": f"{_ADDRESS} Quelle: Kanton {kt}, geodienste.ch. Massgebend ist der ÖREB-Auszug."
       for kt in UMWELT_TOPICS},
}


# --- one run over all projects ----------------------------------------------------------------------------------------


def run(check: Check, places: list[Place], c: httpx.Client, pause: Pause = time.sleep) -> tuple[list[Entry], int]:
    """All hits for all places, and how many places could not be checked. One place failing does not stop the run;
    if every place fails, the source is down: FetchError."""
    entries: list[Entry] = []
    failed = 0
    last: FetchError | None = None
    for p in places:
        try:
            entries += check(c, p, pause)
        except FetchError as exc:
            failed += 1
            last = exc
            log.warning("Projekt %s: %s", p.number, exc)
    if places and failed == len(places) and last is not None:
        raise last
    return entries, failed
