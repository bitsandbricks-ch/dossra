"""Grundstücke API against a real Postgres: search kinds, filters, "Mit Projekt von uns" with project visibility,
Excel export, the Grundbuch card (links only, extracts only when the NAS lets the person see them), the online
fallback, and that owner data is never stored. Needs ``DOSSRA_TEST_DATABASE_URL`` (all tables are dropped)."""

from __future__ import annotations

import io
import os
import time
from datetime import UTC, datetime

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")


def _parcel(egrid, place, kt, number, address, zone, area, years, e=2687000.0, n=1220000.0):
    return {"egrid": egrid, "canton": kt, "municipality": place, "number": number, "address": address, "zone": zone,
            "area_m2": area, "e": e, "n": n, "source": "Test",
            "buildings": [{"egid": int(egrid[-6:]) * 10 + i, "address": address, "year": y, "dwellings": 2}
                          for i, y in enumerate(years)]}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Document, Project, ProjectFolder, ProjectMember, Source, User
    from dossra.core.schema import migrate
    from dossra.modules import parcels as pc
    from dossra.modules import parcels_online as online

    monkeypatch.setattr(online, "lookup", lambda query, client=None, enabled=None: None)  # never reach geo.admin.ch in tests
    monkeypatch.setattr(online, "find_parcels", lambda query, cantons=None, client=None: ([], False))
    monkeypatch.setattr(online, "parcels_of_place", lambda text, cantons=None, client=None: None)
    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    with session_scope() as s:
        lead = User(email="lead@example.ch", name="Lead", role="member", nas_groups=["projekte"])
        other = User(email="other@example.ch", name="Other", role="member", nas_groups=["projekte"])
        s.add_all([lead, other])
        for item in [
            _parcel("CH900000000001", "Oberägeri", "ZG", "1234", "Lindenstrasse 12", "W3", 1240, [1962], 2687420, 1220315),
            _parcel("CH900000000002", "Oberägeri", "ZG", "1240", "Lindenstrasse 16", "W3", 980, [1971]),
            _parcel("CH900000000003", "Oberägeri", "ZG", "2210", "Hauptstrasse 41", "W2", 1560, [1958, 1990]),
            _parcel("CH900000000004", "Ingenbohl", "SZ", "3120", "Axenstrasse 8", "W3", 1870, [1949]),
            _parcel("CH900000000005", "Schwyz", "SZ", "4410", "Bahnhofstrasse 5", "K", 600, [2001]),
        ]:
            pc.upsert(s, item)
        src = Source(name="NAS")
        s.add(src)
        s.flush()
        pr = Project(number="2205", name="MFH Lindenhof", visibility="buero", egrid="CH900000000001")
        secret = Project(number="1701", name="Geheim", visibility="mitglieder", egrid="CH900000000004")
        s.add_all([pr, secret])
        s.flush()
        s.add(ProjectMember(project_id=secret.id, user_id=lead.id, role="leitung"))
        s.add(ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix="Projekte/2205_Lindenhof"))
        now = datetime.now(UTC)
        for path, groups in [("Projekte/2205_Lindenhof/01_Grundlagen/Grundbuchauszug 1234.pdf", ["projekte"]),
                             ("Projekte/2205_Lindenhof/_Intern/Grundbuchauszug Kaufvertrag.pdf", ["leitung"]),
                             ("Projekte/2205_Lindenhof/01_Grundlagen/Situationsplan.pdf", ["projekte"])]:
            s.add(Document(source_id=src.id, ref=path, rel_path=path, name=path.rsplit("/", 1)[-1], ext="pdf",
                           mtime=now, groups=groups))
        principals = {"lead": principal_of(lead), "other": principal_of(other)}

    app = create_app()
    current = {"who": "lead"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    yield {"as": as_}
    reset_engine()
    get_settings.cache_clear()


def _labels(r) -> list[str]:
    return [x["label"] for x in r.json()["items"]]


def test_search_by_address_number_egrid_egid_and_point(env):
    c = env["as"]("lead")
    assert _labels(c.get("/api/grundstuecke", params={"q": "Lindenstrasse Oberaegeri"})) == ["Oberägeri 1234", "Oberägeri 1240"]
    assert _labels(c.get("/api/grundstuecke", params={"q": "Oberägeri 2210"})) == ["Oberägeri 2210"]
    assert _labels(c.get("/api/grundstuecke", params={"q": "CH900000000004"})) == ["Ingenbohl 3120"]
    assert _labels(c.get("/api/grundstuecke", params={"q": "EGID 40"})) == []  # too short for an EGID, text
    assert _labels(c.get("/api/grundstuecke", params={"q": "EGID 000005 0"})) == ["Schwyz 4410"]
    assert _labels(c.get("/api/grundstuecke", params={"q": "2'687'450, 1'220'310"})) == ["Oberägeri 1234"]


def test_filters(env):
    c = env["as"]("lead")
    r = c.get("/api/grundstuecke", params={"kanton": "ZG,SZ", "zone": "W2,W3", "flaeche": "800-2000"})
    assert r.json()["total"] == 4
    assert _labels(r) == ["Ingenbohl 3120", "Oberägeri 1234", "Oberägeri 1240", "Oberägeri 2210"]
    assert _labels(c.get("/api/grundstuecke", params={"baujahr": "1985-1995"})) == ["Oberägeri 2210"]
    assert _labels(c.get("/api/grundstuecke", params={"gemeinde": "Schwyz"})) == ["Schwyz 4410"]
    row = c.get("/api/grundstuecke", params={"q": "Hauptstrasse"}).json()["items"][0]
    assert row["year"] == 1958  # the oldest building
    opts = c.get("/api/grundstuecke/optionen").json()
    assert len(opts["cantons"]) == 26  # also cantons without a stored parcel, to narrow an online search
    assert {x["value"]: x["count"] for x in opts["cantons"] if x["count"]} == {"SZ": 2, "ZG": 3}
    assert {"value": "W3", "count": 3} in opts["zones"]


def test_mit_projekt_respects_project_visibility(env):
    lead = env["as"]("lead").get("/api/grundstuecke", params={"projekt": "mit"})
    assert _labels(lead) == ["Ingenbohl 3120", "Oberägeri 1234"]
    assert lead.json()["items"][0]["project"]["number"] == "1701"
    other = env["as"]("other")
    assert _labels(other.get("/api/grundstuecke", params={"projekt": "mit"})) == ["Oberägeri 1234"]
    rows = other.get("/api/grundstuecke", params={"q": "Axenstrasse"}).json()["items"]
    assert rows[0]["project"] is None  # a member-only project stays hidden
    assert "Ingenbohl 3120" in _labels(other.get("/api/grundstuecke", params={"projekt": "ohne"}))


def test_detail_grundbuch_card(env):
    c = env["as"]("other")
    pid = c.get("/api/grundstuecke", params={"q": "CH900000000001"}).json()["items"][0]["id"]
    d = c.get(f"/api/grundstuecke/{pid}").json()
    assert d["grundbuch"]["blatt"] == "Oberägeri GB 1234"
    assert d["grundbuch"]["owner_lookup"]["url"].startswith("https://")
    # Only the extract the NAS lets this person open, never the one in _Intern.
    assert [x["name"] for x in d["grundbuch"]["extracts"]] == ["Grundbuchauszug 1234.pdf"]
    assert d["projects"][0]["number"] == "2205"
    assert d["buildings"][0]["egid"] == 10
    assert not any("owner" in k or "eigent" in k for k in d)


def test_excel_export(env):
    from openpyxl import load_workbook

    r = env["as"]("lead").get("/api/grundstuecke/export.xlsx", params={"kanton": "ZG"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Grundstücke"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][:4] == ("Parzelle", "Gemeinde", "Kanton", "E-GRID")
    assert [x[0] for x in rows[1:]] == ["1234", "1240", "2210"]
    assert rows[1][9] == "2205 MFH Lindenhof"
    assert "Quellen" in wb.sheetnames


def test_owner_data_is_refused():
    from dossra.modules import parcels as pc

    with pytest.raises(ValueError, match="Eigentümer"):
        pc.upsert(None, {"egrid": "CH1", "owner": "X"})


def test_online_fallback_stores_the_parcel(env, monkeypatch):
    from dossra.modules import parcels_online as online

    seen = []

    def fake(query, client=None, enabled=None):
        seen.append(query.kind)
        return _parcel("CH900000000099", "Unterägeri", "ZG", "877", "Seestrasse 3", "W3", 1105, [1984])

    monkeypatch.setattr(online, "lookup", fake)
    c = env["as"]("lead")
    r = c.get("/api/grundstuecke", params={"q": "Seestrasse 3 Unterägeri"}).json()
    assert r["online"] == {"found": True, "note": None} and _labels_json(r) == ["Unterägeri 877"]
    # Now it is in the register: the next search does not go online again.
    r = c.get("/api/grundstuecke", params={"q": "Seestrasse 3 Unterägeri"}).json()
    assert r["online"] is None and seen == ["text"]


AG = {"municipality": "Birmenstorf", "canton": "AG", "number": "1234", "egrid": "CH298373769556"}
SZ = {"municipality": "Ingenbohl", "canton": "SZ", "number": "1234", "egrid": "CH414023227702"}
STORED = {"municipality": "Oberägeri", "canton": "ZG", "number": "1234", "egrid": "CH900000000001"}


def _online(monkeypatch, found, more=False):
    """Fake geo.admin.ch: the parcels it finds; returns what was fetched in full."""
    from dossra.modules import parcels_online as online

    fetched = []

    def lookup(query, client=None, enabled=None):
        fetched.append(query.egrid or query.text)
        hit = next((x for x in found if x["egrid"] == query.egrid), None)
        return _parcel(hit["egrid"][:-6] + "000077", hit["municipality"], hit["canton"], hit["number"], None, "W2", 500, []) \
            if hit else None

    monkeypatch.setattr(online, "find_parcels", lambda query, cantons=None, client=None: (found, more))
    monkeypatch.setattr(online, "lookup", lookup)
    return fetched


def test_number_alone_offers_all_cantons_and_stores_nothing(env, monkeypatch):
    fetched = _online(monkeypatch, [AG, SZ, STORED], more=True)
    c = env["as"]("lead")
    for q in ("1234", "Parzelle 1234"):
        r = c.get("/api/grundstuecke", params={"q": q}).json()
        assert _labels_json(r) == ["Oberägeri 1234"]  # stored, and no longer the end of the search
        assert r["online"] == {"found": False, "note": None, "more": True, "candidates": [AG, SZ]}
    assert fetched == [] and c.get("/api/grundstuecke").json()["total"] == 5


def test_number_with_municipality_fetches_that_parcel(env, monkeypatch):
    fetched = _online(monkeypatch, [AG, SZ])
    c = env["as"]("lead")
    r = c.get("/api/grundstuecke", params={"q": "Ingenbohl 1234"}).json()
    assert fetched == ["CH414023227702"] and r["online"]["found"] and _labels_json(r) == ["Ingenbohl 1234"]
    r = c.get("/api/grundstuecke", params={"q": "Ingenbohl 1234"}).json()
    assert r["online"] is None and len(fetched) == 1  # stored now


def test_number_leaves_out_cantons_that_are_off(env, monkeypatch):
    from dossra.core.db import session_scope
    from dossra.geodata.service import set_enabled

    fetched = _online(monkeypatch, [AG, SZ])
    with session_scope() as s:
        set_enabled(s, "ag", False, None)
    c = env["as"]("lead")
    assert c.get("/api/grundstuecke", params={"q": "1234"}).json()["online"]["candidates"] == [SZ]
    with session_scope() as s:
        set_enabled(s, "sz", False, None)
    r = c.get("/api/grundstuecke", params={"q": "Ingenbohl 1234"}).json()
    assert "ausgeschaltet oder nicht lizenziert sind: AG, SZ" in r["online"]["note"] and fetched == []


def test_part_of_a_number_is_no_hit(env, monkeypatch):
    _online(monkeypatch, [])
    c = env["as"]("lead")
    assert _labels(c.get("/api/grundstuecke", params={"q": "Oberägeri 221"})) == []  # not 2210
    r = c.get("/api/grundstuecke", params={"q": "Lindenstrasse 12"}).json()
    assert _labels_json(r) == ["Oberägeri 1234"] and r["online"] is None  # a stored address needs no lookup


def test_building_listed_twice_is_stored_once(env):
    """The GWR answers one row per entrance (Hofgarten 3 and 5 in Altdorf are one EGID)."""
    from dossra.core.db import session_scope
    from dossra.core.models import ParcelBuilding
    from dossra.modules import parcels as pc

    data = _parcel("CH900000000050", "Altdorf", "UR", "55", "Hofgarten 5", "W3", 900, [1990])
    data["buildings"].append({**data["buildings"][0], "address": "Hofgarten 3"})
    with session_scope() as s:
        x = pc.upsert(s, data)
        assert [b.address for b in s.query(ParcelBuilding).filter_by(parcel_id=x.id)] == ["Hofgarten 5"]


def test_same_parcel_looked_up_twice_at_once(env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from dossra.core.db import session_scope
    from dossra.core.models import Parcel, ParcelBuilding
    from dossra.modules import parcels as pc

    start = Barrier(4)

    def store(area):
        with session_scope() as s:
            start.wait(10)
            pc.upsert(s, _parcel("CH900000000051", "Altdorf", "UR", "56", "Hofgarten 7", "W3", area, [1990, 1991]))
            time.sleep(0.1)  # the other transactions are inserting meanwhile

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(store, [100, 200, 300, 400]))  # raises if one of them failed
    with session_scope() as s:
        x = s.query(Parcel).filter_by(egrid="CH900000000051").one()
        assert s.query(ParcelBuilding).filter_by(parcel_id=x.id).count() == 2


def _village(monkeypatch, count=70):
    """Fake geo.admin.ch: ``count`` parcels around the centre of Oberägeri, the first of them already stored."""
    from dossra.modules import parcels_online as online

    items = [{"egrid": "CH900000000001" if i == 0 else f"CH8{i:011d}", "number": str(1234 + i), "canton": "ZG",
              "municipality": "Oberägeri", "label": f"Oberägeri {1234 + i}", "address": None, "area_m2": 500 + i,
              "year": 1950 + i, "buildings": 1, "dwellings": None, "e": 2688992.0, "n": 1221262.0, "outline": []}
             for i in range(count)]
    place = {"name": "Oberägeri", "canton": "ZG", "of": None, "others": [], "items": items, "truncated": False}
    monkeypatch.setattr(online, "parcels_of_place",
                        lambda text, cantons=None, client=None: place if text == "Oberägeri" else None)


def test_place_lists_all_its_parcels_with_paging_and_filters(env, monkeypatch):
    _village(monkeypatch)
    c = env["as"]("lead")
    r = c.get("/api/grundstuecke", params={"q": "Oberägeri", "limit": 50}).json()
    assert r["total"] == 3 + 69 and len(r["items"]) == 50  # three stored ones, and the one in both lists only once
    assert r["place"]["name"] == "Oberägeri" and r["items"][0]["id"] and r["items"][3]["id"] is None
    rest = c.get("/api/grundstuecke", params={"q": "Oberägeri", "limit": 50, "offset": 50}).json()
    egrids = [x["egrid"] for x in r["items"] + rest["items"]]
    assert len(egrids) == len(set(egrids)) == 72
    assert c.get("/api/grundstuecke", params={"q": "Oberägeri", "flaeche": "560-565"}).json()["total"] == 6
    assert c.get("/api/grundstuecke", params={"q": "Oberägeri", "baujahr": "2015-"}).json()["total"] == 5
    assert c.get("/api/grundstuecke", params={"q": "Oberägeri", "projekt": "mit"}).json()["total"] == 1
    assert c.get("/api/grundstuecke", params={"q": "Oberägeri", "zone": "W2"}).json()["total"] == 1  # stored ones only
    assert c.get("/api/grundstuecke").json()["total"] == 5  # nothing was stored


def test_place_searches_only_cantons_that_are_on(env, monkeypatch):
    from dossra.core.db import session_scope
    from dossra.geodata.service import set_enabled
    from dossra.modules import parcels_online as online

    asked = []
    monkeypatch.setattr(online, "parcels_of_place", lambda text, cantons=None, client=None: asked.append(cantons))
    c = env["as"]("lead")
    c.get("/api/grundstuecke", params={"q": "Brunnen"})
    with session_scope() as s:
        set_enabled(s, "sz", False, None)
    c.get("/api/grundstuecke", params={"q": "Brunnen"})
    c.get("/api/grundstuecke", params={"q": "Brunnen", "kanton": "SZ"})
    assert "SZ" in asked[0] and "SZ" not in asked[1] and "ZG" in asked[1] and len(asked) == 2


def test_place_in_excel(env, monkeypatch):
    from openpyxl import load_workbook

    _village(monkeypatch)
    r = env["as"]("lead").get("/api/grundstuecke/export.xlsx", params={"q": "Oberägeri"})
    assert len(list(load_workbook(io.BytesIO(r.content))["Grundstücke"].iter_rows())) == 1 + 72


def test_online_off(env, monkeypatch):
    from dossra.core.config import get_settings

    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "false")
    get_settings.cache_clear()
    r = env["as"]("lead").get("/api/grundstuecke", params={"q": "CH123456789012"}).json()
    assert r["total"] == 0 and r["online"] == {"found": False, "note": "Online-Abfragen sind ausgeschaltet."}


def test_map_section_and_click(env, monkeypatch):
    from dossra.modules import parcels_online as online

    def item(egrid):
        return {"egrid": egrid, "number": "1", "canton": "ZG", "label": "X 1", "outline": []}

    monkeypatch.setattr(online, "parcels_in", lambda box, client=None: {
        "items": [item("CH900000000001"), item("CH900000000004"), item("CH900000000077")], "truncated": False})
    c = env["as"]("other")
    items = c.get("/api/grundstuecke/karte", params={"bbox": "8.60,47.13,8.61,47.14"}).json()["items"]
    assert items[0]["id"] and items[0]["zone"] == "W3" and items[0]["project"]["number"] == "2205"
    assert items[1]["id"] and items[1]["project"] is None  # a member-only project stays hidden
    assert items[2]["id"] is None
    assert c.get("/api/grundstuecke/karte", params={"bbox": "8.0,47.0,8.9,47.5"}).status_code == 422  # too big
    assert c.get("/api/grundstuecke/karte", params={"bbox": "x"}).status_code == 422

    found = _parcel("CH900000000077", "Oberägeri", "ZG", "77", None, "W2", 500, [1980])
    found["buildings"][0] |= {"category": "1020", "heating": "7540"}
    monkeypatch.setattr(online, "lookup", lambda query, client=None, enabled=None: found)
    click = {"egrid": "CH900000000077", "lat": 47.13, "lon": 8.6}
    d = c.post("/api/grundstuecke/holen", json=click).json()
    assert d["label"] == "Oberägeri 77"
    assert (d["buildings"][0]["category"], d["buildings"][0]["heating"]) == ("Wohngebäude", "Holz")
    assert c.get(f"/api/grundstuecke/{d['id']}").status_code == 200
    # The click hit the neighbour: nothing is stored under the wrong number.
    assert c.post("/api/grundstuecke/holen", json=click | {"egrid": "CH900000000078"}).status_code == 404

    # A canton that is off: no parcels from it in view.
    from dossra.core.db import session_scope
    from dossra.geodata.service import set_enabled
    with session_scope() as s:
        set_enabled(s, "zg", False, None)
    assert c.get("/api/grundstuecke/karte", params={"bbox": "8.60,47.13,8.61,47.14"}).json()["items"] == []


def _labels_json(r: dict) -> list[str]:
    return [x["label"] for x in r["items"]]


def test_import_an_export_from_the_canton(env, tmp_path, monkeypatch):
    from dossra.core.config import get_settings
    from dossra.geodata import catalog

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    monkeypatch.delitem(catalog.PARTS, "zg.importe", raising=False)
    c = env["as"]("lead")
    ids = {x["label"]: x["id"] for x in c.get("/api/grundstuecke").json()["items"]}
    url = f"/api/grundstuecke/{ids['Schwyz 4410']}/importe"
    body = (b'{"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"zone": "K"}, "geometry": '
            b'{"type": "Point", "coordinates": [2687000, 1220000]}}]}')
    r = c.post(url, files={"file": ("zonen.geojson", body)}, data={"quelle": "AGI Schwyz"})
    assert r.status_code == 201, r.text
    item = r.json()["items"][0]
    assert item["source"] == "AGI Schwyz" and item["features"][0]["values"] == {"zone": "K"} and item["can_delete"]
    assert c.get(f"{url}/{item['id']}").content == body
    # Another person sees the import but cannot delete it; another parcel's address does not reach it.
    other = env["as"]("other")
    assert other.get(url).json()["items"][0]["can_delete"] is False
    assert other.delete(f"{url}/{item['id']}").status_code == 403
    assert other.get(f"/api/grundstuecke/{ids['Ingenbohl 3120']}/importe/{item['id']}").status_code == 404
    # A canton without a part for imports has no checked terms: nothing is stored.
    zug = f"/api/grundstuecke/{ids['Oberägeri 1234']}/importe"
    assert "noch nicht geprüft" in other.get(zug).json()["refusal"]
    assert other.post(zug, files={"file": ("zonen.geojson", body)}).status_code == 422
    assert env["as"]("lead").delete(f"{url}/{item['id']}").json()["items"] == []
    assert not [f for f in tmp_path.rglob("*") if f.is_file()]
