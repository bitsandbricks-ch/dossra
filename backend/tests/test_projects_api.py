"""Projects API against a real Postgres: roles, linked folders and the rule that a project never shows what the NAS
hides. Needs a throwaway database: ``DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test``
(all tables in it are dropped). Skipped when the variable is not set."""

from __future__ import annotations

import os
import uuid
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
    from dossra.core.models import Document, Project, ProjectMember, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()

    def user(name: str, role: str, groups: list[str]) -> User:
        return User(email=f"{name}@example.ch", name=name.title(), role=role, nas_groups=groups)

    def doc(src: Source, path: str, groups: list[str]) -> Document:
        return Document(source_id=src.id, ref=path, rel_path=path, name=path.rsplit("/", 1)[-1], ext="pdf",
                        mtime=datetime.now(UTC), groups=groups)

    with session_scope() as s:
        people = {
            "admin": user("admin", "admin", ["projekte"]),
            "admin_ohne": user("admin_ohne", "admin", []),  # admin without NAS groups: sees no files
            "lead": user("lead", "member", ["projekte"]),
            "mit": user("mit", "member", ["projekte"]),
            "fremd": user("fremd", "member", ["projekte"]),
        }
        s.add_all(people.values())
        src = Source(name="NAS")
        s.add(src)
        s.flush()
        for path, groups in [("Projekte/2401_Muster/Plaene/grundriss.pdf", ["projekte"]),
                             ("Projekte/2401_Muster/_Intern/honorar.pdf", ["leitung"]),
                             ("Projekte/2401xMuster/anderes.pdf", ["projekte"]),
                             ("_Office/Personal/lohn.pdf", ["leitung"])]:
            s.add(doc(src, path, groups))
        pr = Project(number="2401", name="Wohnhaus Muster", visibility="buero")
        secret = Project(number="2499", name="Geheim", visibility="mitglieder")
        s.add_all([pr, secret])
        s.flush()
        s.add_all([ProjectMember(project_id=pr.id, user_id=people["lead"].id, role="leitung"),
                   ProjectMember(project_id=pr.id, user_id=people["mit"].id, role="mitarbeit"),
                   ProjectMember(project_id=secret.id, user_id=people["lead"].id, role="leitung")])
        ids = {k: v.id for k, v in people.items()}
        principals = {k: principal_of(v) for k, v in people.items()}
        ctx = {"src": src.id, "project": pr.id, "secret": secret.id, "users": ids}

    app = create_app()
    current = {"who": "lead"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)  # no `with`: the workers and scheduler do not start

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    ctx["as"] = as_
    yield ctx
    reset_engine()
    get_settings.cache_clear()


def _link(env, who: str, path: str):
    return env["as"](who).post(f"/api/projects/{env['project']}/folders", json={"source_id": str(env["src"]),
                                                                               "path_prefix": path})


def test_folder_picker_lists_only_visible_folders(env):
    c = env["as"]("lead")
    r = c.get(f"/api/projects/{env['project']}/folder-options")
    assert r.status_code == 200
    assert [x["name"] for x in r.json()["sources"]] == ["NAS"]
    top = c.get(f"/api/projects/{env['project']}/folder-options", params={"source_id": str(env["src"])}).json()
    assert [f["name"] for f in top["folders"]] == ["Projekte"]  # _Office holds only files for "leitung"
    sub = c.get(f"/api/projects/{env['project']}/folder-options",
                params={"source_id": str(env["src"]), "path": "Projekte/2401_Muster"}).json()
    assert [f["name"] for f in sub["folders"]] == ["Plaene"]  # _Intern is hidden
    assert sub["files"] == 1


def test_hidden_folder_cannot_be_linked_or_probed(env):
    assert _link(env, "lead", "_Office/Personal").status_code == 404
    r = env["as"]("lead").get(f"/api/projects/{env['project']}/folder-options",
                              params={"source_id": str(env["src"]), "path": "_Office"})
    assert r.status_code == 404
    # Admins do not bypass the NAS groups either.
    assert _link(env, "admin_ohne", "Projekte/2401_Muster").status_code == 404


def test_linked_folder_shows_only_files_the_viewer_may_see(env):
    assert _link(env, "lead", "Projekte/2401_Muster").status_code == 201
    assert _link(env, "lead", "Projekte/2401_Muster").status_code == 409
    d = env["as"]("mit").get(f"/api/projects/{env['project']}").json()
    # The underscore is not a wildcard: 2401xMuster/anderes.pdf is not counted.
    assert [(f["path"], f["files"]) for f in d["folders"]] == [("Projekte/2401_Muster", 1)]
    assert d["hidden_folders"] == 0 and d["my_role"] == "mitarbeit" and d["can_edit"] is False
    d = env["as"]("admin_ohne").get(f"/api/projects/{env['project']}").json()
    assert d["folders"] == [] and d["hidden_folders"] == 1  # no path, no count


def test_roles(env):
    assert _link(env, "mit", "Projekte/2401_Muster").status_code == 403
    c = env["as"]("mit")
    assert c.get(f"/api/projects/{env['project']}/people").status_code == 403
    assert c.patch(f"/api/projects/{env['project']}", json={"phase": "Ausführung"}).status_code == 403
    c = env["as"]("lead")
    assert c.patch(f"/api/projects/{env['project']}", json={"phase": "Ausführung"}).status_code == 200
    assert c.patch(f"/api/projects/{env['project']}", json={"visibility": "mitglieder"}).status_code == 403
    people = c.get(f"/api/projects/{env['project']}/people").json()
    assert {x["name"] for x in people} >= {"Fremd", "Mit"}
    fremd = str(env["users"]["fremd"])
    assert c.put(f"/api/projects/{env['project']}/members", json={"user_id": fremd, "role": "lesen"}).status_code == 200
    roles = {m["name"]: m["role"] for m in c.get(f"/api/projects/{env['project']}").json()["members"]}
    assert roles == {"Fremd": "lesen", "Lead": "leitung", "Mit": "mitarbeit"}
    assert env["as"]("lead").post("/api/projects", json={"number": "2500", "name": "Neu"}).status_code == 403
    assert env["as"]("admin").post("/api/projects", json={"number": "2500", "name": "Neu"}).status_code == 201


def test_member_only_project_is_404_for_others(env):
    assert env["as"]("fremd").get(f"/api/projects/{env['secret']}").status_code == 404
    numbers = [x["number"] for x in env["as"]("fremd").get("/api/projects").json()]
    assert "2499" not in numbers and "2401" in numbers
    assert env["as"]("lead").get(f"/api/projects/{env['secret']}").status_code == 200


def test_unknown_project_is_404(env):
    assert env["as"]("admin").get(f"/api/projects/{uuid.uuid4()}").status_code == 404
