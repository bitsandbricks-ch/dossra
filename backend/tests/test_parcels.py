"""Grundstücke without a database: reading what was typed, ranges, parcel geometry, the ÖREB summary and the online
lookup against recorded geo.admin.ch answers (this container cannot reach geo.admin.ch)."""

from __future__ import annotations

import httpx
import pytest

from dossra.modules import parcels as pc
from dossra.modules import parcels_online as online


@pytest.mark.parametrize(("text", "kind"), [
    ("CH607465170666", "egrid"),
    ("ch 6074 6517 0666", "egrid"),
    ("EGID 190 123 456", "egid"),
    ("190123456", "egid"),
    ("2'687'450, 1'220'310", "coord"),
    ("2687450 1220310", "coord"),
    ("47.1364, 8.6178", "coord"),
    ("Lindenstrasse 12 Oberägeri", "text"),
    ("Oberägeri 1234", "text"),
])
def test_parse_query_kinds(text, kind):
    assert pc.parse_query(text).kind == kind


def test_parse_query_values():
    q = pc.parse_query("EGID 190 123 456")
    assert q.egid == 190123456
    q = pc.parse_query("2'687'450, 1'220'310")
    assert (q.e, q.n) == (2687450.0, 1220310.0)
    q = pc.parse_query("Oberägeri 1234")
    assert (q.place, q.number) == ("Oberägeri", "1234")
    q = pc.parse_query("Parzelle 877")
    assert (q.place, q.number) == (None, "877")


def test_wgs84_to_lv95_matches_swisstopo_example():
    # swisstopo's reference point (old observatory Bern area): 46.95108, 7.43864 -> about 2'600'000 / 1'200'000.
    e, n = pc.wgs84_to_lv95(46.95108, 7.43864)
    assert abs(e - 2600000) < 5 and abs(n - 1200000) < 5
    lat, lon = pc.lv95_to_wgs84(e, n)
    assert abs(lat - 46.95108) < 0.0001 and abs(lon - 7.43864) < 0.0001


@pytest.mark.parametrize(("value", "expected"), [
    ("800-2000", (800, 2000)), ("800-", (800, None)), ("-2000", (None, 2000)), ("1962", (1962, 1962)),
    ("1'000–2'000", (1000, 2000)), ("", (None, None)), (None, (None, None)),
])
def test_parse_range(value, expected):
    assert pc.parse_range(value) == expected


SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [40, 0], [40, 30], [0, 30], [0, 0]],
                                             [[10, 10], [20, 10], [20, 20], [10, 20], [10, 10]]]}


def test_area_subtracts_holes():
    assert online.area(SQUARE) == 40 * 30 - 10 * 10
    assert online.area({"type": "MultiPolygon", "coordinates": [SQUARE["coordinates"][:1]]}) == 1200
    assert online.area(None) is None


def test_inside():
    assert online.inside(5, 5, SQUARE)
    assert not online.inside(50, 5, SQUARE)


OEREB = {"GetExtractByIdResponse": {"extract": {"RealEstate": {
    "EGRID": "CH607465170666", "LandRegistryArea": 1240,
    "RestrictionOnLandownership": [
        {"Theme": {"Code": "ch.Nutzungsplanung.Grundnutzung"}, "TypeCode": "W3", "AreaShare": 1240,
         "SubTheme": {"Text": "Grundnutzung"}, "LegendText": [{"Language": "de", "Text": "Wohnzone 3"}]},
        {"Theme": {"Code": "ch.Laermempfindlichkeitsstufen"}, "TypeCode": "ES2",
         "LegendText": [{"Language": "de", "Text": "ES II"}]},
        {"Theme": {"Code": "ch.Gewaesserraum", "Text": "Gewässerraum"},
         "LegendText": [{"Language": "de", "Text": "Gewässerraum"}]},
    ]}}}}


def _transport(routes: dict[str, dict], calls: list[str]):
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.url.path}?{request.url.query.decode()}")
        for key, body in routes.items():
            if key in str(request.url):
                return httpx.Response(200, json=body)
        return httpx.Response(200, json={"results": []})
    return httpx.MockTransport(handle)


PARCEL_GEOM = {"type": "Polygon", "coordinates": [[[2687400, 1220300], [2687440, 1220300], [2687440, 1220331],
                                                   [2687400, 1220331], [2687400, 1220300]]]}
ROUTES = {
    "SearchServer": {"results": [{"attrs": {"label": "Lindenstrasse 12 <b>6315 Oberägeri</b>", "y": 2687420.0,
                                            "x": 1220315.0}}]},
    "layers=all%3Ach.kantone.cadastralwebmap-farbe": {"results": [{
        "properties": {"egris_egrid": "CH607465170666", "number": "1234", "ak": "ZG", "bfsnr": 1706},
        "geometry": PARCEL_GEOM}]},
    "layers=all%3Ach.bfs.gebaeude_wohnungs_register": {"results": [
        {"properties": {"egid": 190123456, "strname": ["Lindenstrasse"], "deinr": "12", "ggdename": "Oberägeri",
                        "gdekt": "ZG", "gbauj": 1962, "ganzwhg": 6, "gkode": 2687420, "gkodn": 1220315}},
        # On the neighbouring parcel: inside the bounding box query, outside the outline.
        {"properties": {"egid": 190999999, "strname": ["Lindenstrasse"], "deinr": "14", "gkode": 2687460,
                        "gkodn": 1220315}}]},
    "layers=all%3Ach.are.bauzonen": {"results": [{"properties": {"ch_bez_d": "Wohnzonen"}}]},
    "layers=all%3Ach.swisstopo-vd.stand-oerebkataster": {"results": [{
        "properties": {"oereb_webservice": "https://oereb.example.ch/", "kanton": "ZG"}}]},
    "oereb.example.ch/extract/json": OEREB,
}


def test_lookup_puts_together_parcel_buildings_and_oereb():
    calls: list[str] = []
    with httpx.Client(transport=_transport(ROUTES, calls)) as c:
        data = online.lookup(pc.parse_query("Lindenstrasse 12 Oberägeri"), client=c)
    assert data["egrid"] == "CH607465170666" and data["number"] == "1234" and data["canton"] == "ZG"
    assert data["municipality"] == "Oberägeri" and data["address"] == "Lindenstrasse 12"
    assert data["area_m2"] == 1240  # official ÖREB area wins over the outline (40 x 31 = 1240 too)
    assert (data["zone"], data["zone_text"], data["noise_level"]) == ("W3", "Wohnzone 3", "ES II")
    assert data["oereb_note"] == "Gewässerraum"
    assert [b["egid"] for b in data["buildings"]] == [190123456]
    assert data["buildings"][0]["year"] == 1962 and data["buildings"][0]["dwellings"] == 6
    # Only what was typed and points derived from it leave the office.
    assert all("owner" not in x.lower() and "eigent" not in x.lower() for x in calls)
    assert not any(k.lower().startswith(("owner", "eigent")) for k in data)


def test_lookup_finds_nothing():
    with httpx.Client(transport=_transport({}, [])) as c:
        assert online.lookup(pc.parse_query("Nirgendwo 99"), client=c) is None


def test_lookup_by_egid_uses_find():
    calls: list[str] = []
    routes = {**ROUTES, "MapServer/find": {"results": [{"attributes": {"egid": 190123456, "gkode": 2687420,
                                                                        "gkodn": 1220315}}]}}
    with httpx.Client(transport=_transport(routes, calls)) as c:
        data = online.lookup(pc.parse_query("EGID 190123456"), client=c)
    assert data["egrid"] == "CH607465170666"
    assert any("find" in x and "searchField=egid" in x for x in calls)


def test_lookup_network_error_is_german():
    def boom(request):
        raise httpx.ConnectError("no route")
    with httpx.Client(transport=httpx.MockTransport(boom)) as c, pytest.raises(online.LookupError_, match="nicht erreichbar"):
        online.lookup(pc.parse_query("Lindenstrasse 12"), client=c)


def test_grundbuch_links_have_no_owner_data():
    links = pc.grundbuch_links()
    assert "ZG" in links and links["ZG"]["url"].startswith("https://")
    assert all(set(v) <= {"label", "url", "note"} for v in links.values())


def test_lookup_stops_at_a_canton_that_is_off():
    calls: list[str] = []
    with (httpx.Client(transport=_transport(ROUTES, calls)) as c,
          pytest.raises(online.LookupError_, match="Kanton ZG sind ausgeschaltet oder nicht lizenziert")):
        online.lookup(pc.parse_query("Lindenstrasse 12 Oberägeri"), client=c,
                      enabled=lambda key: key != "zg.grundstuecke")
    assert not any("oereb.example.ch" in x for x in calls)


# --- the map: parcels in view -------------------------------------------------------------------------------------------

def _view(request: httpx.Request) -> httpx.Response:
    """Shapes as answered live by api3.geo.admin.ch on 2026-12-21 (Schwyz), shortened."""
    square = {"type": "Polygon", "coordinates": [[[2692380, 1208650], [2692400, 1208650], [2692400, 1208670],
                                                  [2692380, 1208670], [2692380, 1208650]]]}
    if online.L_PARCEL in request.url.params["layers"]:
        return httpx.Response(200, json={"results": [
            {"layerBodId": online.L_PARCEL, "featureId": i, "geometry": square,
             "properties": {"ak": "SZ", "number": nr, "identnd": "SZ0200001372", "egris_egrid": egrid}}
            for i, (nr, egrid) in enumerate([("4827", "CH807840662249"), ("940", "CH992277764029")])]})
    entrance = {"egid": "101499599", "egrid": "CH807840662249", "ggdename": "Schwyz", "ggdenr": 1372, "gdekt": "SZ",
                "strname": ["Kollegiumstrasse"], "gbauj": 2005, "ganzwhg": 2, "gkat": 1020, "genh1": 7540}
    return httpx.Response(200, json={"results": [
        {"layerBodId": online.L_GWR, "featureId": f"101499599_{i}", "attributes": {**entrance, "deinr": nr}}
        for i, nr in enumerate(["7", "7a"])]})


def test_parcels_in_view_with_their_building_facts():
    c = httpx.Client(transport=httpx.MockTransport(_view))
    r = online.parcels_in((2692300, 1208600, 2692500, 1208800), c)
    built, empty = r["items"]
    assert r["truncated"] is False
    assert (built["label"], built["address"], built["area_m2"]) == ("Schwyz 4827", "Kollegiumstrasse 7", 400)
    assert (built["year"], built["buildings"], built["dwellings"]) == (2005, 1, 2)  # two entrances, one building
    lat, lon = built["outline"][0][0]
    assert abs(lat - 47.0225) < 0.001 and abs(lon - 8.6538) < 0.001
    assert (empty["label"], empty["address"], empty["buildings"]) == ("Schwyz 940", None, 0)


def test_dense_section_is_read_in_quarters():
    boxes = []

    def answer(request: httpx.Request) -> httpx.Response:
        if online.L_GWR in request.url.params["layers"]:
            return httpx.Response(200, json={"results": []})
        boxes.append(request.url.params["geometry"])
        count = 201 if len(boxes) == 1 else 60
        geometry = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
        return httpx.Response(200, json={"results": [
            {"geometry": geometry, "properties": {"egris_egrid": f"CH{len(boxes)}-{i}", "number": str(i)}}
            for i in range(count)]})

    r = online.parcels_in((0, 0, 100, 100), httpx.Client(transport=httpx.MockTransport(answer)))
    assert len(boxes) == 5 and boxes[1] == "0.00,0.00,50.00,50.00"
    assert len(r["items"]) == 240 and r["truncated"] is False


def test_a_building_with_two_entrances_is_stored_once():
    data = online.parcel_at(httpx.Client(transport=httpx.MockTransport(_view)), 2692390, 1208660)
    assert [b["egid"] for b in data["buildings"]] == [101499599]


def test_gwr_codes_become_words():
    from dossra.geo import gwr

    assert gwr.label(gwr.ENERGY, "7540") == "Holz"
    assert gwr.label(gwr.CATEGORY, "1020") == "Wohngebäude"
    assert gwr.label(gwr.ENERGY, "Wärmepumpe") == "Wärmepumpe"  # demo data
    assert gwr.label(gwr.ENERGY, "1") is None and gwr.label(gwr.ENERGY, None) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("877", (None, "877", None)),
    ("877 SZ", (None, "877", "SZ")),
    ("Küssnacht SZ 877", ("Küssnacht", "877", "SZ")),
    ("Parzelle 877 Ingenbohl", ("Ingenbohl", "877", None)),
    ("Ingenbohl GB 877", ("Ingenbohl", "877", None)),
    ("Zürich AU877", ("Zürich", "AU877", None)),
])
def test_parse_parcel_number(text, expected):
    q = pc.parse_query(text)
    assert (q.place, q.number, q.canton) == expected


def test_same_place():
    assert pc.same_place("Küssnacht (SZ)", "kuessnacht") and pc.same_place("Biel/Bienne", "Biel")
    assert not pc.same_place("Fraubrunnen", "Brunnen") and not pc.same_place(None, None)


def _hits(*labels: str) -> dict:
    return {"results": [{"attrs": {"label": x, "y": 2688740.5, "x": 1205463.8, "origin": "parcel"}} for x in labels]}


# Labels as geo.admin.ch sends them (recorded 2026-12-21); Liechtenstein has no E-GRID.
NUMBER_877 = _hits("<b>Birmenstorf AG</b> 877 (CH 2983 7376 9556)", "<b>Ingenbohl SZ</b> 877 (CH 4140 2322 7702)",
                   "<b>Lausanne VD</b> DP 877 (CH 6534 8308 4582)", "<b>Basel BS</b> 8771 (CH 4989 7012 6773)",
                   "<b>Vaduz</b> 877 ()")


def test_find_parcels_returns_every_canton_and_only_the_exact_number():
    calls: list[str] = []
    with httpx.Client(transport=_transport({"SearchServer": NUMBER_877}, calls)) as c:
        found, more = online.find_parcels(pc.parse_query("Parzelle 877"), client=c)
        assert [(x["canton"], x["egrid"]) for x in found] == [("AG", "CH298373769556"), ("SZ", "CH414023227702")]
        assert not more and len(calls) == 1
        assert "searchText=877&" in calls[0] and "origins=parcel" in calls[0]  # "Parzelle" would match addresses
        only_sz, _ = online.find_parcels(pc.parse_query("877"), ["SZ"], client=c)
        assert [x["municipality"] for x in only_sz] == ["Ingenbohl"] and "searchText=877+SZ" in calls[1]


def test_exact_needs_the_municipality():
    found = [{"municipality": "Ingenbohl", "egrid": "A"}, {"municipality": "Fraubrunnen", "egrid": "B"}]
    assert online.exact(pc.parse_query("Ingenbohl 877"), found)["egrid"] == "A"
    assert online.exact(pc.parse_query("877"), found) is None
    assert online.exact(pc.parse_query("Brunnen 877"), found) is None
    assert online.exact(pc.parse_query("Ingenbohl 877"), [*found, found[0]]) is None  # same number twice: choose


def test_address_fallback_ignores_fuzzy_hits():
    routes = {"SearchServer": _hits("Chamm 877.1 <b>8877 Murg</b>")}
    with httpx.Client(transport=_transport(routes, [])) as c:
        assert online.locate(c, pc.parse_query("Basel 877")) is None
        assert online.locate(c, pc.parse_query("Chamm 877")) == (2688740.5, 1205463.8)


def test_municipality_is_todays():
    old = {"properties": {"gemname": "Birgisch", "is_current_jahr": False}}
    now = {"properties": {"gemname": "Naters", "is_current_jahr": True}}
    routes = {**ROUTES, "layers=all%3Ach.bfs": {"results": []},
              "layers=all%3Ach.swisstopo.swissboundaries3d": {"results": [old, now]}}
    routes.pop("layers=all%3Ach.bfs.gebaeude_wohnungs_register")
    with httpx.Client(transport=_transport(routes, [])) as c:
        assert online.parcel_at(c, 2687420, 1220315)["municipality"] == "Naters"


def _place(origin: str, label: str, e: float, n: float) -> dict:
    return {"attrs": {"origin": origin, "label": label, "y": e, "x": n}}


# Labels as geo.admin.ch sends them (recorded 2026-12-21).
PLACES = {"results": [
    _place("gg25", "<b>Ingenbohl (SZ)</b>", 2687977, 1206316),
    _place("gazetteer", "<i>Quartierteil</i> <b>Ingenbohl</b> (SZ) - Ingenbohl", 2689463, 1206114),
    _place("gg25", "<b>Buchs (ZH)</b>", 2675557, 1256914), _place("gg25", "<b>Buchs (SG)</b>", 2754503, 1226269),
    _place("gazetteer", "<i>Ort</i> <b>Buchs SG</b> (SG) - Buchs (SG)", 2754500, 1225541),
    _place("gazetteer", "<i>Ausfahrt</i> <b>Buchs</b> (AG) - Buchs (AG)", 2649180, 1248929),
    _place("gazetteer", "<i>Ort</i> <b>Brunnen</b> (VS) - Ergisch", 2621555, 1126372),
    _place("gazetteer", "<i>Ort</i> <b>Brunnen</b> (SZ) - Ingenbohl", 2689060, 1206133),
    _place("gazetteer", "<i>Quartierteil</i> <b>Lindenstrasse</b> (LU) - Luzern", 2664341, 1212369)]}


def _hits_of_places() -> list[dict]:
    from dossra.geo import geoadmin

    with httpx.Client(transport=_transport({"SearchServer": PLACES}, [])) as c:
        return geoadmin.search_places(c, "x")


def test_find_place():
    hits = _hits_of_places()
    place, others = online.find_place(hits, "ingenbohl", [])
    assert (place["name"], place["e"], others) == ("Ingenbohl", 2689463.0, [])  # the village, not the middle of the area
    place, others = online.find_place(hits, "Buchs", [])
    assert (place["canton"], [x["canton"] for x in others]) == ("ZH", ["SG"])  # no motorway exit
    assert online.find_place(hits, "Buchs SG", [])[0]["e"] == 2754500.0
    assert online.find_place(hits, "Buchs", ["SG"])[0]["canton"] == "SG"
    assert online.find_place(hits, "Buchs SG", ["ZH"]) == (None, [])  # SG is switched off
    assert online.find_place(hits, "Lindenstrasse", []) == (None, [])


def test_parcels_of_place_picks_the_village_with_a_postcode_and_keeps_the_answer():
    online._places.clear()
    calls: list[str] = []
    around = {"type": "Polygon", "coordinates": [[[2688000, 1205000], [2690000, 1205000], [2690000, 1207000],
                                                  [2688000, 1207000], [2688000, 1205000]]]}
    routes = {"SearchServer": PLACES,
              "MapServer/find": {"results": [{"properties": {"plz": 6440, "langtext": "Brunnen"}, "geometry": around}]},
              "layers=all%3Ach.kantone.cadastralwebmap-farbe": {"results": [
                  {"properties": {"egris_egrid": "CH414023227702", "number": "877", "ak": "SZ", "identnd": "SZ1"},
                   "geometry": PARCEL_GEOM}]}}
    with httpx.Client(transport=_transport(routes, calls)) as c:
        r = online.parcels_of_place("Brunnen", client=c)
        assert (r["canton"], r["of"], r["others"], len(r["items"])) == ("SZ", "Ingenbohl", ["Brunnen VS"], 1)
        assert "2688660.00%2C1205733.00%2C2689460.00%2C1206533.00" in calls[2]  # 800 m around the centre
        before = len(calls)
        assert online.parcels_of_place(" brunnen ", client=c) is r and len(calls) == before
    online._places.clear()


def test_point_in_lies_inside():
    # A U: its centroid lies in the gap.
    u = {"type": "Polygon", "coordinates": [[[0, 0], [30, 0], [30, 30], [20, 30], [20, 10], [10, 10], [10, 30], [0, 30], [0, 0]]]}
    assert online.inside(*online.point_in(u), u)
