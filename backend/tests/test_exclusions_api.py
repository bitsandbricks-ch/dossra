"""System › Ausschlüsse against a real Postgres: rules are admin-only, counted with examples, and hide files in
/api/search at once (always or for some words), with "ausschluss=aus" to show them anyway.
Needs DOSSRA_TEST_DATABASE_URL (all tables in it are dropped); skipped without it."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

WHEN = datetime(2024, 3, 4, 10, 0, tzinfo=UTC)
FILES = {
    "Projekte/2503/Offerte_Fassade.txt": b"Offerte Fassade Holz\n",
    "99_Archiv/Wettbewerbe/Offerte_alt.txt": b"Offerte Fassade Wettbewerb\n",
    "Vorlagen/Brief.txt": b"Offerte Fassade Vorlage\n",
}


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
    from dossra.modules.indexing import _process_one, push_documents

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    share = tmp_path / "share"
    for rel, data in FILES.items():
        (share / rel).parent.mkdir(parents=True, exist_ok=True)
        (share / rel).write_bytes(data)
    ids = {}
    with session_scope() as s:
        people = {"admin": User(email="a@example.ch", name="Admin", role="admin", nas_groups=["alle"]),
                  "mit": User(email="m@example.ch", name="Mit", role="member", nas_groups=["alle"])}
        s.add_all(people.values())
        src = Source(name="NAS", provider_id="local.folder", settings={"root_path": str(share)})
        s.add(src)
        s.flush()
        ids["source"] = str(src.id)
        for rel in FILES:
            name = rel.rsplit("/", 1)[1]
            d = Document(source_id=src.id, ref=rel, rel_path=rel, name=name, ext="txt", size=len(FILES[rel]),
                         mtime=WHEN, groups=["alle"], status="pending")
            s.add(d)
            s.flush()
            ids[rel] = d.id
        principals = {k: principal_of(v) for k, v in people.items()}
    for rel in FILES:
        _process_one(ids[rel], False)
    with session_scope() as s:
        push_documents(s, [ids[rel] for rel in FILES])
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


def _paths(c, q, **params):
    r = c.get("/api/search", params={"q": q, **params}).json()
    return {h["path"] for h in r["hits"]}, r


def test_members_cannot_see_or_change_rules(env):
    c = env["as"]("mit")
    assert c.get("/api/admin/exclusions").status_code == 403
    assert c.post("/api/admin/exclusions", json={"kind": "ordner", "pattern": "x"}).status_code == 403


def test_bad_rule_is_refused(env):
    c = env["as"]("admin")
    r = c.post("/api/admin/exclusions", json={"kind": "ordner", "pattern": "  "})
    assert r.status_code == 422 and "Muster" in r.json()["detail"]


def test_preview_counts_and_shows_examples(env):
    c = env["as"]("admin")
    r = c.post("/api/admin/exclusions/preview", json={"kind": "ordner", "pattern": "99_Archiv"}).json()
    assert r["files"] == 1 and r["examples"] == ["99_Archiv/Wettbewerbe/Offerte_alt.txt"]


def test_always_rule_hides_at_once_for_everyone_and_can_be_shown(env):
    c = env["as"]("admin")
    rule = c.post("/api/admin/exclusions", json={"kind": "ordner", "pattern": "99_Archiv/Wettbewerbe"}).json()
    listed = c.get("/api/admin/exclusions").json()["rules"]
    assert listed[0]["id"] == rule["id"] and listed[0]["files"] == 1

    found, r = _paths(env["as"]("mit"), "Offerte")
    assert "99_Archiv/Wettbewerbe/Offerte_alt.txt" not in found and len(found) == 2
    assert r["hidden"] == 1 and r["hidden_by"] == ["99_Archiv/Wettbewerbe"]
    found, r = _paths(c, "Offerte", ausschluss="aus")
    assert len(found) == 3 and r["hidden"] == 0

    c = env["as"]("admin")
    c.patch(f"/api/admin/exclusions/{rule['id']}", json={"enabled": False})
    assert len(_paths(c, "Offerte")[0]) == 3
    assert c.delete(f"/api/admin/exclusions/{rule['id']}").status_code == 204
    assert c.get("/api/admin/exclusions").json()["rules"] == []


def test_word_rule_hides_only_for_its_words(env):
    c = env["as"]("admin")
    c.post("/api/admin/exclusions", json={"kind": "datei", "pattern": "Vorlagen/Brief.txt", "words": ["Offerte"],
                                          "source": env["source"]})
    assert "Vorlagen/Brief.txt" not in _paths(c, "Offerten")[0]
    assert "Vorlagen/Brief.txt" in _paths(c, "Fassade")[0]


def test_unknown_rule_is_404(env):
    c = env["as"]("admin")
    assert c.patch("/api/admin/exclusions/nope", json={"enabled": False}).status_code == 404
    assert c.delete("/api/admin/exclusions/nope").status_code == 404
