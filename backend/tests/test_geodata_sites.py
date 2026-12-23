"""Site parts (data modules with ``mode="site"``): what public maps say at each project's address.

No test talks to geo.admin.ch or geodienste.ch. The answers in tests/data/geodata/ were recorded from the real
services on 2026-12-21 (geo.admin.ch from the build container, geodienste.ch through a browser) and are fed back
through httpx.MockTransport. Database tests need DOSSRA_TEST_DATABASE_URL (see test_geodata.py).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest
from test_geodata import TEST_DB, env, needs_db  # noqa: F401  (env is a fixture)

from dossra.geodata import sites
from dossra.geodata.fetchers import FetchError

DATA = Path(__file__).parent / "data" / "geodata"
SCHWYZ = sites.Place(str(uuid.UUID(int=1)), "2026-01", "Rathausplatz", 2692387.25, 1208469.875, "SZ")


def recorded(name: str) -> bytes:
    return (DATA / name).read_bytes()


def transport(routes: dict[str, bytes], calls: list[httpx.Request] | None = None) -> httpx.MockTransport:
    """Answer by the last path segment of the URL (identify, find, SearchServer, or the geodienste topic)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        for key, body in routes.items():
            if key in str(request.url):
                return httpx.Response(200, content=body)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def no_pause(seconds: float) -> None:
    pass


# --- where is the project? -------------------------------------------------------------------------------------------


def test_locate_by_address_uses_lv95_and_canton_from_the_search_answer():
    calls: list[httpx.Request] = []
    with httpx.Client(transport=transport({"SearchServer": recorded("geoadmin_search_address.json")}, calls)) as c:
        e, n, kt = sites.locate(c, address="Hauptplatz 1", municipality="Schwyz", egrid=None, canton=None)
    assert (round(e), round(n), kt) == (2692387, 1208470, "SZ")
    assert calls[0].url.params["searchText"] == "Hauptplatz 1, Schwyz"  # only the address leaves the office


def test_locate_by_egrid_takes_the_middle_of_the_parcel():
    with httpx.Client(transport=transport({"MapServer/find": recorded("geoadmin_find_egrid.json")})) as c:
        e, n, kt = sites.locate(c, address=None, municipality=None, egrid="CH 5077 4039 2265", canton=None)
    assert (round(e), round(n), kt) == (2689467, 1206340, "SZ")


def test_locate_without_address_or_hit_is_none():
    empty = json.dumps({"results": []}).encode()
    with httpx.Client(transport=transport({"SearchServer": empty})) as c:
        assert sites.locate(c, address=None, municipality="Schwyz", egrid=None, canton=None) is None
        assert sites.locate(c, address="Nirgendwo 1", municipality=None, egrid=None, canton="SZ") is None


# --- Ortsbilder und Inventare -----------------------------------------------------------------------------------------


def test_inventare_at_the_rathaus_schwyz():
    calls: list[httpx.Request] = []
    with httpx.Client(transport=transport({"identify": recorded("geoadmin_identify_inventare_schwyz.json")}, calls)) as c:
        hits = sites.check_inventare(c, SCHWYZ, no_pause)
    by_kind = {h.kind: h for h in hits}
    isos = by_kind["Ortsbild (ISOS)"]
    assert isos.title == "ISOS: Schwyz" and isos.url == "https://www.gisos.bak.admin.ch/sites/3294"
    assert "Kleinstadt/Flecken" in isos.summary
    kgs = [h for h in hits if h.kind == "Kulturgut (KGS)"]
    assert [h.title for h in kgs] == ["KGS: Rathaus", "KGS: Schwyz, mittelalterliches-neuzeitliches Dorf"]
    assert kgs[0].summary == "Objekt von nationaler Bedeutung · Hauptplatz 1 · Schwyz"
    for h in hits:
        assert h.external_id.startswith(SCHWYZ.project_id + ":")
        assert h.data["project_id"] == SCHWYZ.project_id and h.place == "Projekt 2026-01 Rathausplatz"
        # no photographer, no pictures: only what identifies the object
        assert "fotograf" not in json.dumps(h.data) and "Zumb" not in json.dumps(h.__dict__, default=str)
    params = calls[0].url.params
    assert params["geometryType"] == "esriGeometryEnvelope" and params["layers"].startswith("all:ch.bak.")
    assert params["geometry"] == "2692357.2,1208439.9,2692417.2,1208499.9"


def test_run_keeps_going_when_one_place_fails_and_reports_a_dead_source():
    def check(c, place, pause):
        if place.number == "bad":
            raise FetchError("api3.geo.admin.ch nicht erreichbar (ConnectError).")
        return [sites._entry(place, "x", "Treffer", kind="Test")]

    good = SCHWYZ
    bad = sites.Place("p2", "bad", "Kaputt", 1, 1)
    entries, failed = sites.run(check, [good, bad], httpx.Client(), no_pause)
    assert len(entries) == 1 and failed == 1
    with pytest.raises(FetchError):
        sites.run(check, [bad], httpx.Client(), no_pause)


def test_check_sites_locates_each_project_once_and_counts():
    from dossra.geodata import service

    routes = {"SearchServer": recorded("geoadmin_search_address.json"),
              "identify": recorded("geoadmin_identify_inventare_schwyz.json")}
    projects = [{"id": SCHWYZ.project_id, "number": "2026-01", "name": "Rathausplatz", "address": "Hauptplatz 1",
                 "municipality": "Schwyz", "egrid": None, "canton": None}]
    with httpx.Client(transport=transport(routes)) as c:
        entries, status = service.check_sites("ch.inventare", projects, client=c, pause=no_pause)
    assert len(entries) == 3 and status == "1 Projekte geprüft, 3 Treffer"


# --- with Postgres -----------------------------------------------------------------------------------------------------


def _project(number: str, visibility: str = "buero") -> str:
    from dossra.core.db import session_scope
    from dossra.core.models import Project

    with session_scope() as s:
        p = Project(number=number, name=f"Projekt {number}", address="Hauptplatz 1", municipality="Schwyz",
                    canton="SZ", visibility=visibility)
        s.add(p)
        s.flush()
        return str(p.id)


def _store_hits(project_ids: list[str], replace: bool = True) -> None:
    from dossra.core.db import session_scope
    from dossra.geodata.service import store

    with session_scope() as s:
        entries = []
        for i, pid in enumerate(project_ids):
            place = sites.Place(pid, f"2026-0{i}", "Test", 2692387, 1208470, "SZ")
            entries.append(sites._entry(place, "isos:1", "ISOS: Schwyz", kind="Ortsbild (ISOS)",
                                        url="https://www.gisos.bak.admin.ch/sites/3294"))
        store(s, "ch.inventare", entries, replace=replace)


@needs_db
def test_site_hits_only_for_projects_the_person_may_see(env):  # noqa: F811
    office = _project("2026-01")
    secret = _project("2026-02", visibility="mitglieder")
    _store_hits([office, secret])

    def hits(role: str) -> list[dict]:
        groups = env(role).get("/api/daten/suche", params={"q": "ISOS"}).json()["groups"]
        return next((g["items"] for g in groups if g["key"] == "ch.inventare"), [])

    assert {x["project"]["id"] for x in hits("admin")} == {office, secret}
    member = hits("member")
    assert [x["project"]["id"] for x in member] == [office]
    assert member[0]["place"].startswith("Projekt 2026-0") and member[0]["url"].startswith("https://www.gisos")
    kinds = [k["key"] for k in env("member").get("/api/daten/arten").json()]
    assert "ch.inventare" in kinds


@needs_db
def test_a_new_run_replaces_old_hits(env):  # noqa: F811
    a, b = _project("2026-01"), _project("2026-02")
    _store_hits([a, b])
    _store_hits([b])
    groups = env("admin").get("/api/daten/suche", params={"q": "*", "art": "ch.inventare"}).json()["groups"]
    assert [x["project"]["id"] for x in groups[0]["items"]] == [b]


@needs_db
def test_site_job_uses_projects_and_records_status(env, monkeypatch):  # noqa: F811
    from dossra.core.config import get_settings
    from dossra.core.jobs import JobContext
    from dossra.geodata import service

    pid = _project("2026-01")
    _project("2026-03")  # a second project without hits
    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "true")
    get_settings.cache_clear()
    seen = {}

    def fake(key, projects):
        seen["projects"] = sorted(p["number"] for p in projects)
        return [sites._entry(sites.Place(pid, "2026-01", "x", 1, 1), "isos:1", "ISOS: Schwyz", kind="ISOS")], "ok"

    monkeypatch.setattr(service, "check_sites", fake)
    ctx = JobContext(job_id=uuid.uuid4(), kind="daten.fetch", payload={"part": "ch.inventare"}, attempt=1,
                     actor_id=None)
    assert service.fetch_part(ctx) == {"fetched": 1, "stored": 1}
    assert seen["projects"] == ["2026-01", "2026-03"]
    part = next(p for p in env("admin").get("/api/admin/daten").json()["modules"][0]["parts"]
                if p["key"] == "ch.inventare")
    assert part["status"] == "ok, 1 gespeichert" and part["can_fetch"] is True and part["mode"] == "site"

    assert env("admin").put("/api/admin/daten/ch.inventare", json={"enabled": False}).status_code == 200
    assert env("admin").put("/api/admin/daten/ch.inventare", json={"enabled": True}).status_code == 200
    from test_geodata import _queued

    assert {"part": "ch.inventare"} in _queued("daten.fetch")


# --- Naturgefahren und Baugrund ----------------------------------------------------------------------------------------

BRUNNEN = sites.Place(str(uuid.UUID(int=2)), "2026-02", "Seeufer", 2688750.0, 1205464.0, "SZ")


def test_gefahren_takes_the_highest_level_of_the_hazard_map_and_waits_between_calls():
    calls: list[httpx.Request] = []
    paused: list[float] = []
    routes = {"gefahrenkarten_v1_3_0": recorded("geodienste_gefahrenkarten_brunnen.gml"),
              "identify": json.dumps({"results": []}).encode()}
    with httpx.Client(transport=transport(routes, calls)) as c:
        hits = sites.check_gefahren(c, BRUNNEN, paused.append)
    assert [h.title for h in hits] == ["Gefahrenkarte: geringe Gefährdung"]
    assert hits[0].summary == "Wasser: geringe Gefährdung · Kanton SZ" and hits[0].data["stufe"] == "gering"
    assert paused == [sites.GEODIENSTE_PAUSE]  # geodienste.ch fair use: 10 requests a minute
    wms = calls[0].url.params
    assert wms["REQUEST"] == "GetFeatureInfo" and wms["QUERY_LAYERS"] == "synoptisches_gefahrengebiet"
    assert wms["BBOX"] == "2688700.0,1205414.0,2688800.0,1205514.0" and wms["I"] == "50"


def test_gefahren_skips_cantons_whose_terms_restrict_use_but_still_reads_the_ground_class():
    calls: list[httpx.Request] = []
    uri = sites.Place("p", "2026-03", "Altdorf", 2658246.0, 1266700.0, "UR")
    with httpx.Client(transport=transport({"identify": recorded("geoadmin_identify_baugrund.json")}, calls)) as c:
        hits = sites.check_gefahren(c, uri, no_pause)
    assert all("geodienste" not in str(r.url) for r in calls)
    assert [h.title for h in hits] == ["Baugrundklasse A", "Baugrundklasse E"]
    assert hits[0].summary == "Seismische Baugrundklasse · SIA261 2003" and hits[0].kind == "Erdbeben"


def test_parse_gml_reads_layers_and_fields_and_rejects_garbage():
    rows = sites.parse_gml(recorded("geodienste_gefahrenkarten_brunnen.gml"))
    assert [layer for layer, _ in rows] == ["synoptisches_gefahrengebiet", "gefahrengebiet_wasser",
                                             "gefahrengebiet_wasser"]
    assert rows[0][1]["Beurteilung_vollständig"] == "vollstaendig"
    with pytest.raises(FetchError):
        sites.parse_gml(b"<html>Service Unavailable")


# --- Belastete Standorte -----------------------------------------------------------------------------------------------


def test_altlasten_from_canton_and_federal_registers():
    ai = sites.Place("p", "2026-04", "Deponie", 2750291.6, 1241379.1, "AI")
    routes = {"kataster_belasteter_standorte": recorded("geodienste_kbs_ai.gml"),
              "identify": recorded("geoadmin_identify_kbs_bund.json")}
    with httpx.Client(transport=transport(routes)) as c:
        hits = sites.check_altlasten(c, ai, no_pause)
    canton = hits[0]
    assert canton.title == "Belasteter Standort 2.1: Ablagerungsstandort"
    assert canton.summary == "Belastet, keine schädlichen oder lästigen Einwirkungen zu erwarten · KbS AI"
    assert canton.url.startswith("https://www.ai.ch/")  # no extract PDF given: the canton's register page
    federal = [h for h in hits[1:]]
    assert federal[0].title.startswith("Belasteter Standort B50012: Betriebsstandort")
    assert federal[0].url == "https://www.kbs.bav.admin.ch/kbs/kbs_bav_B50012.pdf"
    assert "öffentlicher Verkehr (BAV)" in federal[0].summary
    # parcel numbers and EGRIDs of the register are not copied
    assert all("1279" not in json.dumps(h.data) and "CH667" not in json.dumps(h.data) for h in hits)


# --- Zonen und Überlagerungen ------------------------------------------------------------------------------------------


def test_nutzungsplanung_lists_base_zone_and_overlays():
    with httpx.Client(transport=transport({"npl_nutzungsplanung": recorded("geodienste_npl_brunnen.gml")})) as c:
        hits = sites.check_nutzungsplanung(c, BRUNNEN, no_pause)
    assert [h.title for h in hits] == ["Zone: Kernzone 1", "Überlagerung: Gefahrenzone gelb (geringe Gefährdung)",
                                       "Überlagerung: Perimeter Abgrenzung Gefahrenkarte",
                                       "Überlagerung: Bautyp A (Kernzonenplanung)"]
    assert hits[0].summary == "Zentrumszonen · Kernzone · in Kraft · Kanton SZ" and hits[0].kind == "Grundnutzung"


def test_nutzungsplanung_not_asked_where_the_canton_has_no_data_yet():
    zh = sites.Place("p", "2026-05", "Zürich", 2683000.0, 1248000.0, "ZH")
    with httpx.Client(transport=transport({})) as c:
        assert sites.check_nutzungsplanung(c, zh, no_pause) == []
    unknown = sites.Place("p", "2026-06", "?", 2683000.0, 1248000.0, None)
    with httpx.Client(transport=transport({})) as c:
        assert sites.check_nutzungsplanung(c, unknown, no_pause) == []


# --- Bahnlärm ---------------------------------------------------------------------------------------------------------


def test_bahnlaerm_sums_up_the_facade_points():
    near = sites.Place("p", "2026-07", "Am Gleis", 2676601.8, 1238015.4, "ZH")
    with httpx.Client(transport=transport({"identify": recorded("geoadmin_identify_bahnlaerm.json")})) as c:
        hits = sites.check_bahnlaerm(c, near, no_pause)
    assert len(hits) == 1
    assert hits[0].title == "Bahnlärm: bis 57.0 dB(A) Tag, 44.5 dB(A) Nacht"
    assert hits[0].summary == "Empfindlichkeitsstufe IV · 1 Fassadenpunkte im Umkreis von 30 m · BAV"
    with httpx.Client(transport=transport({"identify": json.dumps({"results": []}).encode()})) as c:
        assert sites.check_bahnlaerm(c, near, no_pause) == []


def test_every_site_part_has_a_check_a_note_and_a_search_group():
    from dossra.geodata import catalog

    site_parts = {p.key for p in catalog.PARTS.values() if p.mode == "site"}
    assert site_parts == set(sites.CHECKS) == set(sites.NOTES)
    assert all(catalog.PARTS[k].own_search for k in site_parts)


# --- Kanton Schwyz ----------------------------------------------------------------------------------------------------


def test_denkmal_sz_keeps_inventory_number_sheet_and_archaeology():
    calls: list[httpx.Request] = []
    with httpx.Client(transport=transport({"mapserv_proxy": recorded("sz_denkmal_schwyz.xml")}, calls)) as c:
        hits = sites.CHECKS["sz.denkmal"](c, SCHWYZ, no_pause)
        zurich = sites.Place("p2", "2", "Zürich", 2683000, 1247000, "ZH")
        assert sites.CHECKS["sz.denkmal"](c, zurich, no_pause) == []  # another canton: not asked
    assert len(calls) == 1
    assert [h.title for h in hits] == ["Kantonales Schutzinventar Nr. 01.024", "Kantonales Schutzinventar Nr. 01.025",
                                       "Kantonales Schutzinventar Nr. 01.041", "Archäologische Fundstelle"]
    assert hits[0].url == "https://data.geo.sz.ch/public/Themen/A133a/01.024.pdf"


def test_umwelt_sz_asks_each_topic_with_a_pause():
    routes = {topic: recorded(f"geodienste_sz_{name}.gml") for topic, name in [
        (sites.WATER_ZONES, "gewaesserschutz"), (sites.WATER_SPACE, "gewaesserraum"),
        (sites.FOREST_LINES, "waldabstand"), (sites.PLANNING_ZONES, "planungszonen")]}
    pauses: list[float] = []
    with httpx.Client(transport=transport(routes)) as c:
        hits = sites.CHECKS["sz.umwelt"](c, SCHWYZ, pauses.append)
        assert sites.CHECKS["sz.umwelt"](c, sites.Place("p2", "2", "Zug", 1, 1, "ZG"), pauses.append) == []
    assert pauses == [sites.GEODIENSTE_PAUSE] * 4
    assert {(h.kind, h.title, h.summary) for h in hits} == {
        ("Gewässerschutz", "Gewässerschutzbereich Ao", "Kanton SZ"),
        ("Gewässerschutz", "Gewässerschutzbereich Au", "Kanton SZ"),
        ("Gewässerraum", "Verzicht auf Gewässerraum: Ännet Aa", "in Kraft · Kanton SZ"),
        ("Waldabstand", "Waldabstandslinie", "in Kraft · Kanton SZ"),
        ("Planungszone", "Planungszone KTN 17 und KTN 18", "in Kraft · bis 08.11.2027 · Kanton SZ")}


# --- Kanton Uri -------------------------------------------------------------------------------------------------------

ALTDORF = sites.Place(str(uuid.UUID(int=2)), "2026-02", "Fremdenspital", 2691677, 1193145, "UR")


def test_denkmal_ur_reads_inventory_and_archaeology():
    calls: list[httpx.Request] = []
    routes = {sites.UR_INVENTORY.replace(":", "%3A") + shape: recorded(f"ur_denkmal_{shape}.xml")
              for shape in ("punkte", "linien", "flaechen")}
    routes["archaeologische"] = recorded("ur_denkmal_archaeologie.xml")
    with httpx.Client(transport=transport(routes, calls)) as c:
        hits = sites.CHECKS["ur.denkmal"](c, ALTDORF, no_pause)
        assert sites.CHECKS["ur.denkmal"](c, SCHWYZ, no_pause) == []  # another canton: not asked
    assert len(calls) == 4
    assert len(hits) == 8
    assert ("Fremdenspital mit Kapelle", "Schutzinventar Uri Nr. KE.1201.04 · Bedeutung national · in Kraft") in {
        (h.title, h.summary) for h in hits}
    assert hits[-1].title == "Archäologisches Funderwartungsgebiet: Ortszentrum Altdorf"


def test_umwelt_ur_leaves_out_the_topic_the_canton_does_not_offer():
    calls: list[httpx.Request] = []
    empty = b"<msGMLOutput></msGMLOutput>"
    with httpx.Client(transport=transport({"geodienste.ch": empty}, calls)) as c:
        assert sites.CHECKS["ur.umwelt"](c, ALTDORF, no_pause) == []
    assert len(calls) == 3
    assert not any("gewaesserraum" in str(r.url) for r in calls)


def test_a_wfs_that_refuses_the_query_is_an_error_not_an_empty_answer():
    refused = b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"/>'
    with httpx.Client(transport=transport({"geo.ur.ch": refused})) as c, pytest.raises(FetchError):
        sites.CHECKS["ur.denkmal"](c, ALTDORF, no_pause)


# --- Kanton Luzern ----------------------------------------------------------------------------------------------------


def test_denkmal_lu_joins_the_list_and_the_inventory_and_adds_archaeology():
    luzern = sites.Place("p", "2026-03", "Kapellplatz", 2666010, 1211610, "LU")
    routes = {sites.LU_INVENTORY: recorded("lu_denkmal.json"), sites.LU_ARCHAEOLOGY: recorded("lu_archaeologie.json")}
    with httpx.Client(transport=transport(routes)) as c:
        hits = sites.CHECKS["lu.denkmal"](c, luzern, no_pause)
        assert sites.CHECKS["lu.denkmal"](c, SCHWYZ, no_pause) == []
    assert [h.title for h in hits] == ["Haus Schwytzer von Buonas", "Engelbergerhaus", "St. Peterskapelle",
                                       "Archäologische Fundstelle Nr. 480"]
    assert hits[2].summary == "im Denkmalverzeichnis · Bauinventar: schützenswert · Kirche · Kanton Luzern"
    assert hits[2].data["geschuetzt"] is True


def test_denkmal_lu_error_answer_is_an_error():
    luzern = sites.Place("p", "2026-03", "Kapellplatz", 2666010, 1211610, "LU")
    refused = b'{"error": {"code": 400}}'
    with httpx.Client(transport=transport({"public.geo.lu.ch": refused})) as c, pytest.raises(FetchError):
        sites.CHECKS["lu.denkmal"](c, luzern, no_pause)


# --- Kanton Zürich ----------------------------------------------------------------------------------------------------


def test_denkmal_zh_monuments_and_archaeological_zones():
    rathaus = sites.Place("p", "2026-04", "Rathaus", 2683393, 1247329, "ZH")
    with httpx.Client(transport=transport({"OGDZHWFS": recorded("zh_denkmal.xml")})) as c:
        hits = sites.CHECKS["zh.denkmal"](c, rathaus, no_pause)
        assert sites.CHECKS["zh.denkmal"](c, SCHWYZ, no_pause) == []
    assert ("Rathaus", "Limmatquai 55 · 1694-1701 · Einstufung kantonal · Kanton Zürich") in {
        (h.title, h.summary) for h in hits}
    assert any(h.kind == "Archäologie (Kanton)" and h.title.startswith("Archäologische Zone ZURI") for h in hits)


# --- Kanton Glarus ----------------------------------------------------------------------------------------------------


def test_denkmal_gl_asks_the_older_wfs_version():
    glarus = sites.Place("p", "2026-05", "Stadtkirche", 2723620, 1211020, "GL")
    calls: list[httpx.Request] = []
    with httpx.Client(transport=transport({"wfs.geo.gl.ch": recorded("gl_denkmal.xml")}, calls)) as c:
        hits = sites.CHECKS["gl.denkmal"](c, glarus, no_pause)
        assert sites.CHECKS["gl.denkmal"](c, SCHWYZ, no_pause) == []
    assert calls[0].url.params["VERSION"] == "1.1.0" and calls[0].url.params["TYPENAME"] == sites.GL_TYPES
    assert "Kath. Kirche St. Fridolin" in {h.title for h in hits}


def test_every_canton_on_the_gazette_portal_has_a_module():
    from dossra.geodata import catalog, fetchers

    assert set(fetchers.AMTSBLATT_CANTONS) <= {m.canton for m in catalog.MODULES}
    assert len({v[:2] for v in fetchers.AMTSBLATT_CANTONS.values()}) == len(fetchers.AMTSBLATT_CANTONS)


def test_every_canton_module_has_a_land_register_link_and_an_import_part():
    from dossra.geodata import catalog
    from dossra.modules.parcels import grundbuch_links

    for m in catalog.MODULES:
        if m.canton:
            assert m.canton in grundbuch_links(), m.canton
            assert f"{m.key}.importe" in catalog.PARTS and f"{m.key}.umwelt" in sites.CHECKS
