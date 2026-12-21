"""Project types (Idee 22): the type decides which module parts a project shows, and only licensed types can be picked.

The pure tests need nothing. The API and migration tests need DOSSRA_TEST_DATABASE_URL (skipped without it)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import reset_database

from dossra.core.licence import LicencePayload
from dossra.core.module_registry import module_states
from dossra.modules import licence as licences
from dossra.modules import project_types as pt

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
db = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")
NOW = datetime.now(UTC)


def licence_with(**modules: dict) -> LicencePayload:
    """A version 2 licence valid for a year, with the given module claims."""
    return LicencePayload.model_validate({
        "format": "dossra-licence/2", "licence_id": "L-TEST", "licensee": {"name": "Muster Architektur AG"},
        "issued_at": (NOW - timedelta(days=30)).isoformat(), "not_before": (NOW - timedelta(days=30)).isoformat(),
        "expires_at": (NOW + timedelta(days=365)).isoformat(), "grace_days": 14, "modules": modules,
    })


@pytest.fixture
def mock_licence(monkeypatch):
    """Architektur active, Tech in trial, Ingenieur ended (past grace), the rest never licensed: board Idee 22."""
    lic = licence_with(
        architektur={},
        tech={"trial": True, "until": (NOW + timedelta(days=22)).date().isoformat()},
        ingenieur={"until": (NOW - timedelta(days=60)).date().isoformat()},
    )
    monkeypatch.setattr(licences, "modules", lambda s, now=None: module_states(lic, NOW))
    return lic


def test_every_type_names_a_known_module():
    from dossra.core.module_registry import BY_ID

    assert pt.BY_ID[pt.BASE].module is None
    for t in pt.TYPES:
        assert t.module is None or t.module in BY_ID, t.id
        assert set(t.parts) <= set(pt.PARTS)


def test_only_building_types_have_the_grundstueck_tab():
    with_parcel = {t.id for t in pt.TYPES if pt.has_part(t.id, "grundstueck")}
    assert with_parcel == {"architektur", "ingenieur", "immobilien"}
    assert not pt.has_part("tech", "grundstueck")
    assert not pt.has_part("unbekannt", "grundstueck")


def test_preset_decides_the_default_type():
    assert pt.type_for_preset("architektur") == "architektur"
    assert pt.type_for_preset("it") == "tech"
    assert pt.type_for_preset("nur_dateisuche") == "allgemein"
    assert pt.type_for_preset(None) == "allgemein"


def test_options_follow_the_licence(mock_licence, monkeypatch):
    monkeypatch.setattr(pt.features, "get", lambda s: {"preset": "architektur"})
    got = pt.options(None)  # type: ignore[arg-type]
    by = {t["id"]: t for t in got["types"]}
    assert got["default"] == "architektur"
    assert by["allgemein"]["selectable"] and by["allgemein"]["licensed"]
    assert by["architektur"]["selectable"] and by["architektur"]["state"] == "active"
    assert by["tech"]["selectable"] and by["tech"]["state"] == "trial"
    # Ended: still licensed (existing projects keep it) but not for new projects.
    assert by["ingenieur"]["licensed"] and not by["ingenieur"]["selectable"]
    assert not by["treuhand"]["licensed"] and not by["treuhand"]["selectable"]


def test_default_falls_back_to_allgemein_without_the_module(mock_licence, monkeypatch):
    monkeypatch.setattr(pt.features, "get", lambda s: {"preset": "treuhand"})
    assert pt.options(None)["default"] == "allgemein"  # type: ignore[arg-type]


def test_ended_module_keeps_its_parts_read_only(mock_licence):
    info = pt.info(None, "ingenieur")  # type: ignore[arg-type]
    assert info["parts"] == ["grundstueck"] and info["writable"] is False
    assert pt.part_writable(None, "architektur", "grundstueck")  # type: ignore[arg-type]
    assert not pt.part_writable(None, "ingenieur", "grundstueck")  # type: ignore[arg-type]
    assert not pt.part_writable(None, "tech", "grundstueck")  # type: ignore[arg-type]


# --- API and migration --------------------------------------------------------------------------------------------


@pytest.fixture
def api(monkeypatch, mock_licence):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Project, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    with session_scope() as s:
        admin = User(email="admin@example.ch", name="Admin", role="admin", nas_groups=["projekte"])
        s.add(admin)
        old = Project(number="2019", name="Statik Brücke Muota", type="ingenieur")
        s.add(old)
        s.flush()
        who, old_id = principal_of(admin), old.id
    app = create_app()
    app.dependency_overrides[principal] = lambda: who
    yield TestClient(app), old_id
    reset_engine()
    get_settings.cache_clear()


@db
def test_types_endpoint(api):
    c, _ = api
    r = c.get("/api/projects/types")
    assert r.status_code == 200
    assert r.json()["default"] == "architektur"
    assert {t["id"] for t in r.json()["types"] if t["selectable"]} == {"allgemein", "architektur", "tech"}


@db
def test_create_with_type_and_default(api):
    c, _ = api
    r = c.post("/api/projects", json={"number": "2231", "name": "Schulhaus Seefeld"})
    assert r.status_code == 201 and r.json()["type"] == "architektur"
    r = c.post("/api/projects", json={"number": "T-014", "name": "Netzwerk Umbau", "type": "tech"})
    assert r.status_code == 201 and r.json()["type"] == "tech"
    d = c.get(f"/api/projects/{r.json()['id']}").json()
    assert d["type_info"] == {"id": "tech", "label": "Tech", "parts": [], "writable": True}


@db
def test_unlicensed_or_ended_type_is_refused_for_new_projects(api):
    c, _ = api
    r = c.post("/api/projects", json={"number": "3001", "name": "Mandat", "type": "treuhand"})
    assert r.status_code == 402 and "Modul Treuhand" in r.json()["detail"]
    assert c.post("/api/projects", json={"number": "3002", "name": "Brücke", "type": "ingenieur"}).status_code == 402
    assert c.post("/api/projects", json={"number": "3003", "name": "X", "type": "gibtsnicht"}).status_code == 422


@db
def test_ended_module_project_keeps_type_and_tabs_read_only(api):
    c, old = api
    d = c.get(f"/api/projects/{old}").json()
    assert d["type"] == "ingenieur"
    assert d["type_info"]["parts"] == ["grundstueck"] and d["type_info"]["writable"] is False
    # Other fields can still change; the type stays as long as it is not changed.
    assert c.patch(f"/api/projects/{old}", json={"phase": "Realisierung", "type": "ingenieur"}).status_code == 200
    # Moving to a licensed type works; moving back to the ended one does not.
    assert c.patch(f"/api/projects/{old}", json={"type": "allgemein"}).status_code == 200
    assert c.patch(f"/api/projects/{old}", json={"type": "ingenieur"}).status_code == 402


@db
def test_list_filters_by_type(api):
    c, _ = api
    c.post("/api/projects", json={"number": "T-014", "name": "Netzwerk Umbau", "type": "tech"})
    assert [p["number"] for p in c.get("/api/projects", params={"status": "", "typ": "tech"}).json()] == ["T-014"]
    assert {p["type"] for p in c.get("/api/projects").json()} == {"ingenieur", "tech"}


@db
@pytest.mark.parametrize(("preset", "expected"), [(None, "architektur"), ("it", "tech"), ("eigene", "allgemein")])
def test_migration_gives_existing_projects_the_preset_type(monkeypatch, preset, expected):
    import json

    from alembic import command
    from sqlalchemy import text

    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine
    from dossra.core.schema import alembic_config

    get_settings.cache_clear()
    reset_engine()
    engine = get_engine()
    reset_database(engine)
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0006")
        conn.execute(text("INSERT INTO project (id, number, name, status, visibility, tags, created_at) "
                          "VALUES (gen_random_uuid(), '2205', 'MFH Lindenhof', 'aktiv', 'buero', '{}', now())"))
        if preset:
            conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES ('features', :v, now())"),
                         {"v": json.dumps({"preset": preset})})
        command.upgrade(cfg, "0007")
        assert conn.execute(text("SELECT type FROM project")).scalar() == expected
    reset_engine()
    get_settings.cache_clear()
