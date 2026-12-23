"""Start page API (Idee 3) against a real Postgres: every card counts with the person's own NAS groups and leaves out
member-only projects they are not in. Needs ``DOSSRA_TEST_DATABASE_URL`` (a throwaway database, all tables dropped).
Skipped when the variable is not set."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Document, DocumentPage, Project, ProjectFolder, ProjectMember, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()

    docs = {}
    with session_scope() as s:
        people = {
            "mit": User(email="mit@example.ch", name="Lea Muster", role="member", nas_groups=["projekte"]),
            "lead": User(email="lead@example.ch", name="Lead", role="member", nas_groups=["projekte", "leitung"]),
        }
        s.add_all(people.values())
        src = Source(name="Demo")
        s.add(src)
        s.flush()
        old = datetime(2026, 1, 5, tzinfo=UTC)
        for key, path, groups in [("plan", "Projekte/2401_Muster/Plaene/grundriss.pdf", ["projekte"]),
                                  ("text", "Projekte/2401_Muster/baubeschrieb.pdf", ["projekte"]),
                                  ("intern", "Projekte/2401_Muster/_Intern/honorar.pdf", ["leitung"]),
                                  ("geheim", "Projekte/2499_Geheim/vertrag.pdf", ["projekte"]),
                                  ("foto", "Projekte/2401_Muster/Fotos/IMG_1.jpg", ["projekte"])]:
            d = Document(source_id=src.id, ref=path, rel_path=path, name=path.rsplit("/", 1)[-1],
                         ext=path.rsplit(".", 1)[-1], mtime=old, groups=groups, status="indexed")
            s.add(d)
            s.flush()
            docs[key] = d.id
        # baubeschrieb has text; the other PDFs are scans without any
        s.add(DocumentPage(document_id=docs["text"], page_no=1, label="S. 1", text="Baubeschrieb Holzbau"))
        pr = Project(number="2401", name="Wohnhaus Muster", phase="Ausführung", visibility="buero")
        secret = Project(number="2499", name="Geheim", visibility="mitglieder")
        s.add_all([pr, secret])
        s.flush()
        s.add_all([ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix="Projekte/2401_Muster"),
                   ProjectFolder(project_id=secret.id, source_id=src.id, path_prefix="Projekte/2499_Geheim"),
                   ProjectMember(project_id=secret.id, user_id=people["lead"].id, role="leitung")])
        principals = {k: principal_of(v) for k, v in people.items()}
        ctx = {"docs": {k: str(v) for k, v in docs.items()}, "project": str(pr.id)}

    app = create_app()
    current = {"who": "mit"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    def age(key: str, days: int) -> None:
        """Make a file look first seen ``days`` ago and unchanged since."""
        with session_scope() as s:
            d = s.get(Document, docs[key])
            d.created_at = d.mtime = datetime.now(UTC) - timedelta(days=days)

    ctx["as"], ctx["age"] = as_, age
    yield ctx
    reset_engine()
    get_settings.cache_clear()


def test_counts_only_what_the_person_may_see(env):
    r = env["as"]("mit").get("/api/start").json()
    assert r["name"] == "Lea"
    # plan, text, foto; not the leitung file, not the member-only project 2499
    assert r["files"] == 3
    assert r["projects_total"] == 1
    assert [p["number"] for p in r["projects"]] == ["2401"]
    assert r["projects"][0]["new"] == 3
    assert r["news"]["new_files"] == 3
    assert r["news"]["new_in_mine"] == 0  # mit is in no project
    # only the plan is a scan without text: baubeschrieb has text, photos are not scans, the rest is hidden
    assert r["news"]["scans_without_text"] == 1
    assert r["news"]["scan_folders"] == ["Plaene"]
    assert r["news"]["first_scan"] == env["docs"]["plan"]


def test_my_projects_first_and_new_in_mine(env):
    r = env["as"]("lead").get("/api/start").json()
    assert [p["number"] for p in r["projects"]] == ["2499"]  # the project lead works on
    assert r["projects"][0]["new"] == 1
    assert r["news"]["new_files"] == 5
    assert r["news"]["new_in_mine"] == 1


def test_old_files_are_not_new(env):
    for key in ("plan", "text", "foto"):
        env["age"](key, 30)
    r = env["as"]("mit").get("/api/start").json()
    assert r["news"]["new_files"] == 0
    assert r["projects"][0]["new"] == 0


def test_opened_files_newest_first_and_only_visible(env):
    lead = env["as"]("lead")
    for key in ("intern", "plan"):
        assert lead.get(f"/api/files/{env['docs'][key]}").status_code == 200
    opened = lead.get("/api/start").json()["opened"]
    assert [o["name"] for o in opened] == ["grundriss.pdf", "honorar.pdf"]
    assert opened[0]["folder"] == "Plaene"
    assert opened[0]["project"]["number"] == "2401"
    # Each person sees only their own; a file mit cannot see never shows up.
    mit = env["as"]("mit")
    assert mit.get("/api/start").json()["opened"] == []
    assert mit.get(f"/api/files/{env['docs']['intern']}").status_code == 404
    assert mit.get("/api/start").json()["opened"] == []


def test_saved_search_counts_new_files_since_last_opened(env, monkeypatch):
    from dossra.api import search as search_api

    monkeypatch.setattr(search_api, "search", lambda **kw: {"hits": [{"id": env["docs"]["plan"]},
                                                                      {"id": env["docs"]["text"]}]})
    for key in ("plan", "text"):
        env["age"](key, 30)
    mit = env["as"]("mit")
    sid = mit.post("/api/saved-searches", json={"name": "Pläne", "query": "grundriss", "scope": "privat"}).json()["id"]
    saved = mit.get("/api/start").json()["saved"]
    assert saved == [{"id": sid, "name": "Pläne", "query": "grundriss", "types": [], "scope": "privat",
                      "group_name": None, "project": None, "mine": True, "new": 0}]
    env["age"]("plan", -1)  # changed after the search was last opened
    assert mit.get("/api/start").json()["saved"][0]["new"] == 1
    # Opening it again starts the count from now
    with_future = datetime.now(UTC) + timedelta(days=2)
    from dossra.core.db import session_scope
    from dossra.core.models import SavedSearchSeen

    assert mit.post(f"/api/saved-searches/{sid}/seen").status_code == 204
    with session_scope() as s:
        s.query(SavedSearchSeen).update({"seen_at": with_future})
    assert mit.get("/api/start").json()["saved"][0]["new"] == 0
    assert env["as"]("lead").post(f"/api/saved-searches/{sid}/seen").status_code == 404
    assert env["as"]("lead").get("/api/start").json()["saved"] == []  # privat: only mit sees it
