"""A fake geo.admin.ch and cantonal ÖREB service for tests: answers shaped like the real services (field names from
https://api3.geo.admin.ch/rest/services/api/MapServer/<layer> and the federal ÖREB extract 2.0), with example values.
No network: plug ``transport()`` into an httpx.Client."""

from __future__ import annotations

import json

import httpx

E, N = 2687250.0, 1220430.0
EGRID = "CH123456789012"
OEREB_BASE = "https://oereb.example-kanton.ch/oereb"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
PDF = b"%PDF-1.7\n% Beispiel-Auszug\n"

SQUARE = [[E - 20, N - 15], [E + 20, N - 15], [E + 22, N + 18], [E - 18, N + 20], [E - 20, N - 15]]


def de(text: str) -> list[dict]:
    return [{"Language": "de", "Text": text}]


EXTRACT = {"GetExtractByIdResponse": {"extract": {
    "CreationDate": "2026-12-18T10:00:00",
    "RealEstate": {
        "EGRID": EGRID, "Number": "1234", "IdentDN": "ZG0000000001", "LandRegistryArea": 1240,
        "MunicipalityName": "Oberägeri", "Canton": "ZG",
        "RestrictionOnLandownership": [
            {"Theme": {"Code": "ch.Nutzungsplanung", "Text": de("Nutzungsplanung (kantonal/kommunal)")},
             "SubTheme": {"Code": "ch.ZG.NutzungsplanungGrundnutzung", "Text": de("Grundnutzung")},
             "LegendText": de("Wohnzone 3 (W3)"), "TypeCode": "W3", "AreaShare": 1240,
             "LegalProvisions": [{"Title": de("Bauordnung der Gemeinde"),
                                  "TextAtWeb": de("https://example.org/bauordnung.pdf")}]},
            {"Theme": {"Code": "ch.Laermempfindlichkeitsstufen", "Text": de("Lärmempfindlichkeitsstufen")},
             "LegendText": de("Empfindlichkeitsstufe II"), "TypeCode": "ES_II", "AreaShare": 1240},
        ]},
    "ConcernedTheme": [{"Code": "ch.Nutzungsplanung", "Text": de("Nutzungsplanung (kantonal/kommunal)")},
                       {"Code": "ch.Laermempfindlichkeitsstufen", "Text": de("Lärmempfindlichkeitsstufen")}],
    "NotConcernedTheme": [{"Code": "ch.Gewaesserraum", "Text": de("Gewässerraum")},
                          {"Code": "ch.BelasteteStandorte", "Text": de("Kataster der belasteten Standorte")},
                          {"Code": "ch.Waldabstandslinien", "Text": de("Waldabstandslinien")}],
}}}

IDENTIFY = {
    "ch.kantone.cadastralwebmap-farbe": [{"number": "1234", "egris_egrid": EGRID, "identnd": "ZG0000000001",
                                          "ak": "ZG", "realestate_type": "Liegenschaft"}],
    "ch.swisstopo-vd.stand-oerebkataster": [{"oereb_webservice": OEREB_BASE, "gemeindename": "Oberägeri",
                                             "bfs_nr": 1706, "kanton": "ZG"}],
    "ch.bfe.solarenergie-eignung-daecher": [{"klasse": 4, "stromertrag": 15000, "flaeche": 80},
                                            {"klasse": 3, "stromertrag": 6000, "flaeche": 40},
                                            {"klasse": 1, "stromertrag": 900, "flaeche": 20}],
    "ch.bafu.gefahren-baugrundklassen": [{"bgk": "C", "referenz": "SIA 261"}],
    "ch.are.bauzonen": [{"ch_bez_d": "Wohnzonen"}],
}
NOT_QUERYABLE = {"ch.bafu.gefahren-gefaehrdungszonen", "ch.bafu.laerm-strassenlaerm_tag",
                 "ch.bafu.laerm-strassenlaerm_nacht", "ch.bafu.gefaehrdungskarte-oberflaechenabfluss"}
GWR = [{"egid": 190123456, "gbauj": 1962, "ganzwhg": 6, "gastw": 4, "garea": 310, "gkat": 1020, "genh1": 7530,
        "strname_deinr": "Lindenweg 4", "gkode": E + 2, "gkodn": N + 3, "egrid": EGRID}]


def transport(*, missing: set[str] | None = None, down: set[str] | None = None, calls: list | None = None):
    """``missing``: layers that answer with nothing. ``down``: hosts that answer 503."""
    missing, down = missing or set(), down or set()

    def handle(request: httpx.Request) -> httpx.Response:
        url, q = request.url, request.url.params
        if calls is not None:
            calls.append(str(url))
        if url.host in down:
            return httpx.Response(503)
        if url.host == "api3.geo.admin.ch":
            path = url.path
            if path.endswith("/SearchServer"):
                if "Nirgendwo" in q["searchText"]:
                    return httpx.Response(200, json={"results": []})
                return httpx.Response(200, json={"results": [{"attrs": {
                    "label": "<b>Lindenweg 4</b> 6315 Oberägeri", "origin": "address", "y": E, "x": N}}]})
            if path.endswith("/identify"):
                layers = q["layers"].removeprefix("all:").split(",")
                if set(layers) & NOT_QUERYABLE:  # as the real service: these layers cannot be queried
                    return httpx.Response(400, json={"error": {"code": 400, "message": "No GeoTable was found"}})
                results = []
                for layer in layers:
                    if layer in missing:
                        continue
                    for i, attrs in enumerate(IDENTIFY.get(layer, [])):
                        item = {"layerBodId": layer, "featureId": i, "properties": attrs}
                        if layer == "ch.kantone.cadastralwebmap-farbe" and q.get("returnGeometry") == "true":
                            item["geometry"] = {"type": "Polygon", "coordinates": [SQUARE]}
                        results.append(item)
                if layers == ["ch.bfs.gebaeude_wohnungs_register"] and layers[0] not in missing:
                    results = [{"layerBodId": layers[0], "featureId": 1, "properties": g} for g in GWR]
                return httpx.Response(200, json={"results": results})
            if path.endswith("/find"):
                layer = q["layer"]
                if layer in missing:
                    return httpx.Response(200, json={"results": []})
                if layer == "ch.bfs.gebaeude_wohnungs_register" and q["searchText"] == EGRID:
                    # one row per dwelling in the real layer: the same building twice
                    return httpx.Response(200, json={"results": [{"layerBodId": layer, "featureId": 1,
                                                                  "attributes": g} for g in GWR + GWR]})
                if layer == "ch.kantone.cadastralwebmap-farbe" and q["searchText"] == EGRID:
                    return httpx.Response(200, json={"results": [{
                        "layerBodId": layer, "featureId": 1, "properties": IDENTIFY[layer][0],
                        "geometry": {"type": "Polygon", "coordinates": [SQUARE]}}]})
                return httpx.Response(200, json={"results": []})
            if path.endswith("/height"):
                return httpx.Response(200, json={"height": "742.34"})
        if url.host == "wms.geo.admin.ch":
            return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
        if url.host == "oereb.example-kanton.ch":
            if url.path.startswith("/nix/"):  # a misconfigured service: an HTML page instead of the extract
                return httpx.Response(200, content=b"<html>Wartung</html>", headers={"content-type": "text/html"})
            if url.path.endswith("/extract/json/"):
                return httpx.Response(200, content=json.dumps(EXTRACT).encode(),
                                      headers={"content-type": "application/json"})
            if url.path.endswith("/extract/pdf/"):
                return httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})
            if url.path.endswith("/getegrid/json/"):
                return httpx.Response(200, json={"GetEGRIDResponse": [{"egrid": EGRID, "number": "1234",
                                                                        "identDN": "ZG0000000001", "type": "RealEstate"}]})
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def client(**kw) -> httpx.Client:
    return httpx.Client(transport=transport(**kw))
