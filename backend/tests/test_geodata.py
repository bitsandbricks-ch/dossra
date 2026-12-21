"""Public data modules (Idee 17): catalogue rules, the simap.ch reader, the search language for stored entries, and
the switches, jobs and search against a real Postgres.

The database tests need DOSSRA_TEST_DATABASE_URL (a database ending in _test); they are skipped without it. No test
talks to simap.ch: the reader is fed recorded answers through httpx.MockTransport.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import httpx
import pytest

from dossra.geodata import catalog
from dossra.geodata.fetchers import (
    AMTSBLATT_API,
    SIMAP_API,
    FetchError,
    amtsblatt_entry,
    fetch_amtsblatt,
    fetch_simap,
    simap_entry,
)
from dossra.geodata.service import web_query

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")
if TEST_DB and not os.environ.get("CI") and not TEST_DB.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("DOSSRA_TEST_DATABASE_URL must name a database ending in _test: the tests empty every table.")

# Shape of one project in the simap search answer (fields as in simap.yaml), with example values.
PROJECT = {
    "id": "0b4c3a52-1111-4f5e-9a0e-1234567890ab", "projectNumber": "281234",
    "title": {"de": "Neubau Schulhaus Musterdorf, Architekturleistungen", "fr": None, "it": None, "en": None},
    "procOfficeName": {"de": "Gemeinde Musterdorf", "fr": None}, "pubType": "tender",
    "publicationDate": "2026-12-14", "publicationId": "p-1", "publicationNumber": "1300001",
    "orderAddress": {"cantonId": "SZ", "postalCode": "6430", "city": "Schwyz"},
    "projectType": "construction", "processType": "open", "corrected": False,
}


# --- catalogue ---------------------------------------------------------------------------------------------------------


def test_catalogue_keys_are_unique_and_every_part_names_its_terms():
    keys = [p.key for m in catalog.MODULES for p in m.parts] + [m.key for m in catalog.MODULES]
    assert len(keys) == len(set(keys))
    for m in catalog.MODULES:
        for p in m.parts:
            assert p.key.startswith(m.key + "."), p.key
            assert p.mode in catalog.MODES
            assert p.access in catalog.ACCESS_TYPES
            assert p.terms and p.terms_url.startswith("https://"), f"{p.key}: terms not checked"
            if p.mode == "link":
                assert p.own_search and p.link_url and "{q}" in p.link_url


def test_mock_defaults_municipality_figures_and_climate_off():
    off = {p.key for p in catalog.PARTS.values() if not p.default_on}
    assert off == {"ch.gemeindezahlen", "ch.klima", "sz.foerderung"}


def test_sources_needing_a_request_are_never_fetched():
    from dossra.geodata.fetchers import FETCHERS

    for p in catalog.PARTS.values():
        if p.access is catalog.ON_REQUEST:
            assert p.mode == "pending" and p.key not in FETCHERS


# --- simap reader ------------------------------------------------------------------------------------------------------


def test_simap_entry_maps_fields():
    e = simap_entry(PROJECT)
    assert e.external_id == PROJECT["id"]
    assert e.title.startswith("Neubau Schulhaus")
    assert e.kind == "Ausschreibung"
    assert e.published == date(2026, 12, 14)
    assert e.place == "6430 Schwyz" and e.canton == "SZ"
    assert e.summary == "Gemeinde Musterdorf · Projekt 281234"
    assert e.url.endswith(PROJECT["id"])
    assert simap_entry({"title": {"de": "ohne id"}}) is None


def test_simap_entry_falls_back_to_other_languages():
    e = simap_entry({**PROJECT, "title": {"de": None, "fr": "Nouvelle école"}, "pubType": "something_new"})
    assert e.title == "Nouvelle école" and e.kind == "something_new"


def test_fetch_simap_sends_only_cantons_and_dates_and_follows_pages():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        assert str(request.url).startswith(SIMAP_API)
        if "lastItem" not in request.url.params:
            return httpx.Response(200, json={"projects": [PROJECT], "pagination": {"lastItem": "abc", "itemsPerPage": 20}})
        return httpx.Response(200, json={"projects": [{**PROJECT, "id": "second"}], "pagination": {"lastItem": None}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        out = fetch_simap(["SZ", "UR"], today=date(2026, 12, 21), client=client)
    assert [e.external_id for e in out] == [PROJECT["id"], "second"]
    first = calls[0].params
    assert first.get_list("orderAddressCantons") == ["SZ", "UR"]
    assert first["newestPublicationFrom"] == "2026-10-22" and first["newestPublicationUntil"] == "2026-12-21"
    assert set(first.keys()) == {"lang", "newestPublicationFrom", "newestPublicationUntil", "orderAddressCantons"}
    assert calls[1].params["lastItem"] == "abc"


def test_fetch_simap_without_canton_or_on_error_says_why():
    with pytest.raises(FetchError, match="Kein Kanton"):
        fetch_simap([])
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as client, \
            pytest.raises(FetchError, match="simap.ch nicht erreichbar"):
        fetch_simap(["SZ"], client=client)


# --- Amtsblattportal: building applications ----------------------------------------------------------------------------

AMTSBLATT = Path(__file__).parent / "data" / "geodata" / "amtsblatt_sz_baugesuche.json"


def test_amtsblatt_entry_keeps_meta_only():
    item = json.loads(AMTSBLATT.read_text())["content"][0]
    e = amtsblatt_entry(item, "amtsblatt.sz.ch")
    assert e.title == "Baugesuch - Muota, Asetstrasse - Eschwäldli, Schwyz" and e.kind == "Baugesuch"
    assert e.published == date(2026, 12, 17) and e.canton == "SZ" and e.place == "6430 Schwyz"
    assert e.summary == "Gemeinde Schwyz - Abteilung Hochbau · BA-SZ05-0000001971"
    assert e.url == "https://amtsblatt.sz.ch/#!/search/publications/detail/fbb65c8c-49eb-4bec-9c40-1f68a464a0f7"
    assert e.data["expires"] == "2027-01-17"


def test_fetch_amtsblatt_asks_only_for_building_applications_of_known_cantons():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        assert str(request.url).startswith(AMTSBLATT_API)
        return httpx.Response(200, content=AMTSBLATT.read_bytes())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        out = fetch_amtsblatt(["SZ", "UR"], today=date(2026, 12, 21), client=client)
    assert len(out) == 3 and len(calls) == 1  # UR is not on the portal: not asked
    params = calls[0].params
    assert params["tenant"] == "kabsz" and params["subRubrics"] == "BA-SZ05"
    assert params["publicationStates"] == "PUBLISHED" and params["publicationDate.start"] == "2026-10-22"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert fetch_amtsblatt(["SZ"], today=date(2027, 1, 18), client=client) == []  # expired: dropped
    with pytest.raises(FetchError, match="Amtsblattportal"):
        fetch_amtsblatt(["UR"])


# --- search language ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("q", "expected"), [
    ("Schulhaus UND Schwyz", "Schulhaus Schwyz"),
    ("Schulhaus ODER Turnhalle", "Schulhaus or Turnhalle"),
    ("Schulhaus NICHT Sanierung", "Schulhaus -Sanierung"),
    ('"Neubau Schulhaus" -Wettbewerb', '"Neubau Schulhaus" -Wettbewerb'),
    ("titel:Schul* (Holz~1)", "Schul Holz"),
    ("*", ""),
    ("UND ODER", None),
])
def test_web_query(q, expected):
    assert web_query(q) == expected


# --- with Postgres -----------------------------------------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "false")
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from dossra.app import create_app
    from dossra.core import auth
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Base, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    migrate()
    with get_engine().begin() as conn:
        names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {names} CASCADE"))
    tokens = {}
    with session_scope() as s:
        for role in ("admin", "member"):
            u = User(email=f"{role}@buero.test", name=role, role=role, nas_groups=[])
            s.add(u)
            s.flush()
            tokens[role] = auth.create_session(s, u)
    app = create_app()  # no `with`: the embedded workers and scheduler stay off

    def client(role: str) -> TestClient:
        c = TestClient(app)
        c.cookies.set("dossra_session", tokens[role])
        return c

    yield client
    reset_engine()
    get_settings.cache_clear()


def _store_tenders():
    from dossra.core.db import session_scope
    from dossra.geodata.service import store

    with session_scope() as s:
        store(s, "ch.ausschreibungen", [simap_entry(PROJECT), simap_entry({
            **PROJECT, "id": "t2", "title": {"de": "Sanierung Turnhalle Brunnen"}, "pubType": "award",
            "orderAddress": {"cantonId": "SZ", "postalCode": "6440", "city": "Brunnen"}})])


def _queued(kind: str) -> list[dict]:
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Job

    with session_scope() as s:
        return [j.payload for j in s.scalars(select(Job).where(Job.kind == kind, Job.status == "queued"))]


@needs_db
def test_overview_lists_modules_parts_access_and_other_cantons(env):
    admin = env("admin")
    r = admin.get("/api/admin/daten")
    assert r.status_code == 200
    body = r.json()
    assert [m["key"] for m in body["modules"]] == [m.key for m in catalog.MODULES]
    parts = {p["key"]: p for m in body["modules"] for p in m["parts"]}
    assert parts["ch.ausschreibungen"]["access"]["label"] == "Fair use"
    assert parts["ch.ausschreibungen"]["status"] == "Noch nicht abgefragt"
    assert parts["ch.klima"]["enabled"] is False and parts["ch.gwr"]["enabled"] is True
    assert parts["ch.baugesuche"]["access"]["key"] == "fair_use" and parts["ch.baugesuche"]["can_fetch"] is True
    codes = [c["code"] for c in body["cantons"]]
    built = {m.canton for m in catalog.MODULES if m.canton}
    assert codes == [code for code, _ in catalog.CANTONS if code not in built]
    assert {a["key"] for a in body["access"]} == {"download", "kartendienst", "fair_use", "anfrage"}
    assert env("member").get("/api/admin/daten").status_code == 403


@needs_db
def test_switching_off_deletes_entries_and_on_fetches(env):
    admin = env("admin")
    _store_tenders()
    assert admin.get("/api/admin/daten").json()["modules"][0]["parts"][1]["items"] == 2

    assert admin.put("/api/admin/daten/ch.ausschreibungen", json={"enabled": False}).json()["enabled"] is False
    parts = {p["key"]: p for p in admin.get("/api/admin/daten").json()["modules"][0]["parts"]}
    assert parts["ch.ausschreibungen"]["items"] == 0 and parts["ch.ausschreibungen"]["switched_on"] is False

    assert admin.put("/api/admin/daten/ch.ausschreibungen", json={"enabled": True}).json()["enabled"] is True
    assert {"part": "ch.ausschreibungen"} in _queued("daten.fetch")
    assert admin.put("/api/admin/daten/xx", json={"enabled": True}).status_code == 404


@needs_db
def test_module_off_turns_its_parts_off_but_keeps_their_switches(env):
    admin = env("admin")
    _store_tenders()
    admin.put("/api/admin/daten/ch", json={"enabled": False})
    ch = admin.get("/api/admin/daten").json()["modules"][0]
    assert ch["enabled"] is False
    assert all(not p["enabled"] for p in ch["parts"])
    assert next(p for p in ch["parts"] if p["key"] == "ch.gwr")["switched_on"] is True
    kinds = env("member").get("/api/daten/arten").json()
    assert [k for k in kinds if k["key"].startswith("sz.")] == [
        {"key": "sz.zonen", "name": "Zonen und Bauvorschriften"}, {"key": "sz.grundstuecke", "name": "Grundstücke"},
        {"key": "sz.umwelt", "name": "Umwelt"}, {"key": "sz.denkmal", "name": "Denkmal und Archäologie"}]
    assert not any(k["key"].startswith("ch.") for k in kinds)
    from dossra.core.db import session_scope
    from dossra.geodata import is_enabled

    with session_scope() as s:
        assert not is_enabled(s, "ch.gwr") and is_enabled(s, "sz.grundstuecke") and not is_enabled(s, "nope")


@needs_db
def test_search_groups_for_stored_and_linked_parts(env):
    _store_tenders()
    member = env("member")
    groups = {g["key"]: g for g in member.get("/api/daten/suche", params={"q": "Schulhaus"}).json()["groups"]}
    tenders = groups["ch.ausschreibungen"]
    assert tenders["total"] == 1 and tenders["items"][0]["title"].startswith("Neubau Schulhaus")
    assert "Keine amtliche Publikation" in tenders["note"]
    assert groups["ch.gwr"]["link"]["url"] == "/grundstuecke?q=Schulhaus"
    assert "ch.inventare" not in groups  # site part: no hits stored, no group
    assert "ch.baugesuche" not in groups  # nothing fetched yet: no group

    only = member.get("/api/daten/suche", params={"q": "Turnhalle ODER Schulhaus", "art": "ch.ausschreibungen"}).json()
    assert [g["key"] for g in only["groups"]] == ["ch.ausschreibungen"] and only["groups"][0]["total"] == 2
    none = member.get("/api/daten/suche", params={"q": "Schulhaus NICHT Musterdorf", "art": "ch.ausschreibungen"})
    assert none.json()["groups"] == []


@needs_db
def test_fetch_job_respects_outbound_switch_and_stores(env, monkeypatch):
    import uuid

    from dossra.core.jobs import JobContext
    from dossra.geodata import fetchers, service

    ctx = JobContext(job_id=uuid.uuid4(), kind="daten.fetch", payload={"part": "ch.ausschreibungen"}, attempt=1,
                     actor_id=None)
    assert service.fetch_part(ctx) == {"skipped": "outbound off"}
    status = env("admin").get("/api/admin/daten").json()["modules"][0]["parts"][1]
    assert "ausgeschaltet" in status["status"] and status["last_ok"] is False

    from dossra.core.config import get_settings

    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "true")
    get_settings.cache_clear()
    seen = {}

    def fake(cantons):
        seen["cantons"] = cantons
        return [simap_entry(PROJECT)]

    monkeypatch.setitem(fetchers.FETCHERS, "ch.ausschreibungen", fake)
    monkeypatch.setitem(service.FETCHERS, "ch.ausschreibungen", fake)
    assert service.fetch_part(ctx) == {"fetched": 1, "stored": 1}
    assert seen["cantons"] == [m.canton for m in catalog.MODULES if m.canton]
    part = env("admin").get("/api/admin/daten").json()["modules"][0]["parts"][1]
    assert part["items"] == 1 and part["last_ok"] is True and part["status"] == "1 abgerufen, 1 gespeichert"


@needs_db
def test_search_options_offer_the_art_filter(env):
    kinds = env("member").get("/api/search/options").json()["kinds"]
    assert [k["key"] for k in kinds] == ["ch.baugesuche", "ch.ausschreibungen", "ch.gwr", "ch.inventare", "ch.gefahren",
                                         "ch.altlasten", "ch.nutzungsplanung", "ch.laerm", "sz.zonen",
                                         "sz.grundstuecke", "sz.umwelt", "sz.denkmal", "ur.grundstuecke", "ur.umwelt",
                                         "ur.denkmal"]


@needs_db
def test_a_canton_without_a_module_has_its_own_switch(env):
    from dossra.core.db import session_scope
    from dossra.geodata import is_enabled

    admin = env("admin")
    with session_scope() as s:
        assert is_enabled(s, "zh") and is_enabled(s, "zh.grundstuecke")
        assert not is_enabled(s, "xx.grundstuecke") and not is_enabled(s, "ch.nichts")
    assert admin.put("/api/admin/daten/zh", json={"enabled": False}).json() == {"key": "zh", "enabled": False}
    with session_scope() as s:
        assert not is_enabled(s, "zh.grundstuecke") and is_enabled(s, "ag.grundstuecke")
    assert admin.put("/api/admin/daten/zh", json={"enabled": True}).json()["enabled"] is True
