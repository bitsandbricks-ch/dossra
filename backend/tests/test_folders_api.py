"""Folder browser API (Idee 7) against a real Postgres: it never shows a folder the NAS hides, not even its name or a
count. Needs a throwaway database: ``DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test``
(all tables in it are dropped). Skipped when the variable is not set."""

from __future__ import annotations

import os
from datetime import UTC, datetime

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
    from dossra.core.models import Document, Project, ProjectFolder, ProjectMember, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()

    with session_scope() as s:
        people = {
            "mit": User(email="mit@example.ch", name="Mit", role="member", nas_groups=["projekte"]),
            "lead": User(email="lead@example.ch", name="Lead", role="member", nas_groups=["projekte", "leitung"]),
            "admin_ohne": User(email="a@example.ch", name="Admin", role="admin", nas_groups=[]),
        }
        s.add_all(people.values())
        src = Source(name="Demo")
        s.add(src)
        s.flush()
        for path, groups in [("Projekte/2401_Muster/Plaene/grundriss.pdf", ["projekte"]),
                             ("Projekte/2401_Muster/Plaene/schnitt.pdf", ["projekte"]),
                             ("Projekte/2401_Muster/baubeschrieb.pdf", ["projekte"]),
                             ("Projekte/2401_Muster/_Intern/honorar.pdf", ["leitung"]),
                             ("Projekte/2499_Geheim/vertrag.pdf", ["projekte"]),
                             ("_Office/Personal/lohn.pdf", ["leitung"]),
                             ("liesmich.txt", ["*"])]:
            s.add(Document(source_id=src.id, ref=path, rel_path=path, name=path.rsplit("/", 1)[-1],
                           ext=path.rsplit(".", 1)[-1], mtime=datetime(2026, 1, 5, tzinfo=UTC), groups=groups,
                           status="indexed"))
        pr = Project(number="2401", name="Wohnhaus Muster", visibility="buero")
        secret = Project(number="2499", name="Geheim", visibility="mitglieder")
        s.add_all([pr, secret])
        s.flush()
        s.add_all([ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix="Projekte/2401_Muster"),
                   ProjectFolder(project_id=secret.id, source_id=src.id, path_prefix="Projekte/2499_Geheim"),
                   ProjectMember(project_id=secret.id, user_id=people["lead"].id, role="leitung")])
        principals = {k: principal_of(v) for k, v in people.items()}
        ctx = {"src": str(src.id), "project": str(pr.id)}

    app = create_app()
    current = {"who": "mit"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    ctx["as"] = as_
    yield ctx
    reset_engine()
    get_settings.cache_clear()


def _folder(env, who: str, path: str):
    return env["as"](who).get(f"/api/folders/{env['src']}", params={"pfad": path})


def test_sources_list_only_visible_files(env):
    r = env["as"]("mit").get("/api/folders").json()
    # mit sees 3 files of 2401 and liesmich.txt; not the _Intern file, not the member-only project 2499
    assert r["sources"] == [{"id": env["src"], "name": "Demo", "files": 4}]
    assert env["as"]("admin_ohne").get("/api/folders").json()["sources"] == [{"id": env["src"], "name": "Demo",
                                                                               "files": 1}]  # only the "*" file


def test_folder_lists_subfolders_files_and_project(env):
    r = _folder(env, "mit", "Projekte/2401_Muster")
    assert r.status_code == 200
    d = r.json()
    assert d["path"] == "Projekte/2401_Muster"
    assert [lv["path"] for lv in d["levels"]] == ["", "Projekte", "Projekte/2401_Muster"]
    assert [f["name"] for f in d["levels"][-1]["folders"]] == ["Plaene"]  # _Intern is hidden
    assert [f["name"] for f in d["levels"][1]["folders"]] == ["2401_Muster"]  # 2499 is member-only
    assert [f["name"] for f in d["files"]] == ["baubeschrieb.pdf"]  # only files directly in the folder
    assert d["project"]["number"] == "2401"
    root = _folder(env, "mit", "").json()
    assert [f["name"] for f in root["files"]] == ["liesmich.txt"]
    assert [f["name"] for f in root["levels"][0]["folders"]] == ["Projekte"]  # _Office is hidden


def test_hidden_folders_answer_like_missing_ones(env):
    for path in ["Projekte/2401_Muster/_Intern", "_Office", "_Office/Personal", "Projekte/2499_Geheim", "Gibt/Es/Nicht"]:
        r = _folder(env, "mit", path)
        assert r.status_code == 404, path
        assert r.json()["detail"] == "Ordner nicht gefunden."
    assert _folder(env, "lead", "Projekte/2499_Geheim").status_code == 200  # a member sees it
    assert _folder(env, "lead", "_Office/Personal").status_code == 200  # and has the NAS group
    assert _folder(env, "admin_ohne", "Projekte").status_code == 404  # admins do not bypass the NAS groups

