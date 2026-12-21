"""System › Funktionen against a real Postgres: presets, single switches, the indexer reading only switched-on
content, re-reading after a change, areas hiding norms from search, and /me telling the web app what to show.
Needs DOSSRA_TEST_DATABASE_URL (all tables in it are dropped); skipped without it."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

NOTE = b"Sitzung 12: Fenster bestellen\n"
WHEN = datetime(2024, 3, 4, 10, 0, tzinfo=UTC)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Document, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    share = tmp_path / "share"
    share.mkdir()
    (share / "notiz.txt").write_bytes(NOTE)
    (share / "plan.dxf").write_bytes(b"0\nEOF\n")
    with session_scope() as s:
        people = {"admin": User(email="a@example.ch", name="Admin", role="admin", nas_groups=["alle"]),
                  "mit": User(email="m@example.ch", name="Mit", role="member", nas_groups=["alle"])}
        s.add_all(people.values())
        src = Source(name="NAS", provider_id="local.folder", settings={"root_path": str(share)})
        s.add(src)
        s.flush()
        ids = {}
        for name in ("notiz.txt", "plan.dxf"):
            d = Document(source_id=src.id, ref=name, rel_path=name, name=name, ext=name.rsplit(".", 1)[1],
                         size=(share / name).stat().st_size, mtime=WHEN, groups=["alle"], status="pending")
            s.add(d)
            s.flush()
            ids[name] = d.id
        principals = {k: principal_of(v) for k, v in people.items()}
    app = create_app()
    current = {"who": "admin"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    ids["as"] = as_
    yield ids
    reset_engine()
    get_settings.cache_clear()


def _doc(doc_id):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage

    with session_scope() as s:
        d = s.get(Document, doc_id)
        pages = list(s.scalars(select(DocumentPage.text).where(DocumentPage.document_id == doc_id)))
        return {"status": d.status, "error": d.error, "pages": pages}


def test_nothing_saved_means_architektur_and_setup_not_done(env):
    r = env["as"]("admin").get("/api/admin/features").json()
    assert r["preset"] == "architektur" and r["setup_done"] is False
    assert r["areas"]["projects"] and r["areas"]["norms"] and r["content"]["ocr"]
    assert r["content"]["music"] is False
    assert set(r["presets"]) == {"architektur", "ingenieur", "it", "treuhand", "immobilien", "handwerk", "privat",
                                 "nur_dateisuche"}


def test_a_preset_sets_switches_and_renames_projects(env):
    c = env["as"]("admin")
    r = c.put("/api/admin/features", json={"preset": "treuhand"}).json()
    assert r["preset"] == "treuhand" and r["setup_done"] is True
    assert r["labels"] == {"project": "Mandant", "projects": "Mandanten", "new_project": "Neuer Mandant"}
    assert r["areas"]["norms"] is False and r["content"]["plans"] is False
    me = c.get("/api/auth/me").json()["features"]
    assert me["labels"]["projects"] == "Mandanten" and me["areas"]["norms"] is False


def test_a_switch_by_hand_makes_the_preset_custom_and_keeps_its_labels(env):
    c = env["as"]("admin")
    c.put("/api/admin/features", json={"preset": "immobilien"})
    r = c.put("/api/admin/features", json={"areas": {"norms": False}}).json()
    assert r["preset"] == "eigene" and r["areas"]["norms"] is False
    assert r["labels"]["projects"] == "Liegenschaften"


def test_unknown_preset_or_switch_is_refused(env):
    c = env["as"]("admin")
    assert c.put("/api/admin/features", json={"preset": "zahnarzt"}).status_code == 422
    assert c.put("/api/admin/features", json={"content": {"gesichter": True}}).status_code == 422


def test_members_cannot_change_features(env):
    assert env["as"]("mit").put("/api/admin/features", json={"preset": "privat"}).status_code == 403
    assert env["as"]("mit").get("/api/auth/me").json()["features"]["areas"]["projects"] is True


def test_switched_off_content_is_found_by_name_only_and_switching_on_reads_it_again(env):
    from dossra.modules.indexing import SWITCHED_OFF, _process_one

    c = env["as"]("admin")
    r = c.put("/api/admin/features", json={"content": {"text": False}}).json()
    assert "txt" in r["reread"]
    _process_one(env["notiz.txt"], False)
    d = _doc(env["notiz.txt"])
    assert d["pages"] == [] and d["error"] == SWITCHED_OFF

    from sqlalchemy import func, select, update

    from dossra.core.db import session_scope
    from dossra.core.models import Document, Job

    with session_scope() as s:
        s.execute(update(Document).values(status="indexed"))
    r = c.put("/api/admin/features", json={"content": {"text": True}}).json()
    with session_scope() as s:
        assert s.get(Document, env["notiz.txt"]).status == "pending"
        assert s.get(Document, env["plan.dxf"]).status == "indexed"  # plans did not change
        assert s.scalar(select(func.count()).select_from(Job).where(Job.kind == "index.process_pending")) >= 1
    _process_one(env["notiz.txt"], False)
    assert "Fenster bestellen" in _doc(env["notiz.txt"])["pages"][0]


def test_reads_decides_per_file_type():
    from dossra.modules.features import PRESETS, _from_preset, reads

    f = _from_preset("privat")
    assert reads(f, "mp3") == (True, True, True)
    assert reads(f, "ifc")[0] is False
    f = _from_preset("nur_dateisuche")
    # images are still read for OCR, without the photo metadata page
    assert reads(f, "jpg") == (True, True, False)
    assert reads(f, "pln")[0] is True  # name-only types are not affected
    assert set(PRESETS["architektur"]["content"]) == {"text", "ocr", "photos", "videos", "plans", "music"}


def test_norms_area_off_hides_norms_from_search(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Norm
    from dossra.modules.indexing import reindex_norms

    with session_scope() as s:
        s.add(Norm(code="TEST 901", title="Brandschutz im Holzbau", edition="2020", publisher="TEST"))
    reindex_norms()
    c = env["as"]("admin")
    assert c.get("/api/search", params={"q": "Brandschutz"}).json()["norms"]
    c.put("/api/admin/features", json={"areas": {"norms": False}})
    assert c.get("/api/search", params={"q": "Brandschutz"}).json()["norms"] == []
    c.put("/api/admin/features", json={"areas": {"norms": True}})
    assert c.get("/api/search", params={"q": "Brandschutz"}).json()["norms"]
