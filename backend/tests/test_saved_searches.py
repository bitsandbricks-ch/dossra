"""Saved searches: scopes, permissions, and that results are always filtered by the viewer's own NAS groups.

Needs Postgres. Set DOSSRA_TEST_DATABASE_URL to an empty database (its tables are dropped and created again), e.g.
  DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test uv run pytest
Without it these tests are skipped.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from conftest import reset_database

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """A fresh database and index with an example office: Muster Architektur AG."""
    os.environ["DOSSRA_DATABASE_URL"] = TEST_DB
    os.environ["DOSSRA_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    os.environ["DOSSRA_EMBEDDED_WORKERS"] = "0"
    os.environ["DOSSRA_EMBEDDED_SCHEDULER"] = "false"
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine
    from dossra.search.index import reset_index

    get_settings.cache_clear()
    reset_engine()
    reset_index()
    reset_database(get_engine())
    from dossra.core.schema import migrate

    migrate()
    yield
    reset_index()


@pytest.fixture(scope="module")
def office(env):
    """People, projects and two indexed files. Anna is admin; Ben is in 'projekte'; Clara is in 'leitung' only."""
    from dossra.core import auth
    from dossra.core.db import session_scope
    from dossra.core.models import ROLE_ADMIN, Document, DocumentPage, Project, ProjectMember, Source, User
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        anna = User(email="anna@example.ch", name="Anna Admin", role=ROLE_ADMIN, nas_groups=["projekte", "leitung"])
        ben = User(email="ben@example.ch", name="Ben Beispiel", nas_groups=["projekte"])
        clara = User(email="clara@example.ch", name="Clara Muster", nas_groups=["leitung"])
        dario = User(email="dario@example.ch", name="Dario Demo", nas_groups=["projekte"])
        s.add_all([anna, ben, clara, dario])
        s.flush()
        open_p = Project(number="2101", name="Schulhaus Seeblick", visibility="buero")
        secret = Project(number="2102", name="Villa Waldrand", visibility="mitglieder")
        s.add_all([open_p, secret])
        s.flush()
        s.add_all([ProjectMember(project_id=open_p.id, user_id=ben.id, role="leitung"),
                   ProjectMember(project_id=open_p.id, user_id=dario.id, role="lesen"),
                   ProjectMember(project_id=secret.id, user_id=clara.id, role="mitarbeit")])
        src = Source(name="Demo", provider_id="local.folder", default_groups=["projekte"])
        s.add(src)
        s.flush()
        now = datetime.now(UTC)
        public = Document(source_id=src.id, ref="a", rel_path="Projekte/2101/Brandschutzkonzept.pdf",
                          name="Brandschutzkonzept.pdf", ext="pdf", mtime=now, status="indexed", groups=["projekte"])
        payroll = Document(source_id=src.id, ref="b", rel_path="Büro/Brandschutz Lohnliste.pdf",
                           name="Brandschutz Lohnliste.pdf", ext="pdf", mtime=now, status="indexed", groups=["leitung"])
        s.add_all([public, payroll])
        s.flush()
        s.add_all([DocumentPage(document_id=public.id, page_no=1, label="1", text="Brandschutz Fluchtweg Treppenhaus"),
                   DocumentPage(document_id=payroll.id, page_no=1, label="1", text="Brandschutz Kurs Kosten")])
        s.flush()
        push_documents(s, [public.id, payroll.id])
        users = {u.name.split()[0].lower(): u for u in (anna, ben, clara, dario)}
        tokens = {k: auth.create_session(s, u) for k, u in users.items()}
        ids = {"open": open_p.id, "secret": secret.id}
    return {"tokens": tokens, "projects": ids}


def client(office, who: str):
    from fastapi.testclient import TestClient

    from dossra.app import create_app

    c = TestClient(create_app())
    c.cookies.set("dossra_session", office["tokens"][who])
    return c


def save(office, who: str, **body) -> dict:
    r = client(office, who).post("/api/saved-searches", json={"name": "Test", **body})
    assert r.status_code == 201, r.text
    return r.json()


def names(office, who: str) -> set[str]:
    return {x["name"] for x in client(office, who).get("/api/saved-searches").json()}


def test_private_search_is_only_for_the_owner(office):
    save(office, "ben", name="Bens Brandschutz", query="Brandschutz")
    assert "Bens Brandschutz" in names(office, "ben")
    assert "Bens Brandschutz" not in names(office, "anna")  # admins do not see private searches either


def test_office_search_needs_an_admin_and_everyone_sees_it(office):
    r = client(office, "ben").post("/api/saved-searches", json={"name": "Nope", "scope": "buero"})
    assert r.status_code == 403
    save(office, "anna", name="Büro Brandschutz", query="Brandschutz", scope="buero")
    for who in ("anna", "ben", "clara", "dario"):
        assert "Büro Brandschutz" in names(office, who)


def test_team_search_is_for_group_members_only(office):
    r = client(office, "ben").post("/api/saved-searches", json={"name": "x", "scope": "gruppe", "group_name": "leitung"})
    assert r.status_code == 403  # Ben is not in 'leitung'
    save(office, "clara", name="Leitung Kosten", query="Kosten", scope="gruppe", group_name="leitung")
    assert "Leitung Kosten" in names(office, "anna")
    assert "Leitung Kosten" not in names(office, "ben")


def test_project_search_follows_project_visibility_and_roles(office):
    secret = str(office["projects"]["secret"])
    opened = str(office["projects"]["open"])
    # Dario only reads the open project: may not save there.
    r = client(office, "dario").post("/api/saved-searches", json={"name": "x", "scope": "projekt", "project_id": opened})
    assert r.status_code == 403
    save(office, "ben", name="Seeblick Pläne", scope="projekt", project_id=opened)
    assert "Seeblick Pläne" in names(office, "dario")
    save(office, "clara", name="Waldrand Notizen", scope="projekt", project_id=secret)
    assert "Waldrand Notizen" in names(office, "anna")
    assert "Waldrand Notizen" not in names(office, "ben")  # member-only project
    # Saving with a project Ben cannot see answers 404, not 403.
    r = client(office, "ben").post("/api/saved-searches", json={"name": "x", "project_id": secret})
    assert r.status_code == 404


def test_project_filter_hides_a_shared_search_from_people_outside_the_project(office):
    save(office, "anna", name="Waldrand fürs Büro", scope="buero", project_id=str(office["projects"]["secret"]))
    assert "Waldrand fürs Büro" not in names(office, "ben")


def test_results_are_filtered_by_the_viewers_own_groups(office):
    x = save(office, "anna", name="Alles Brandschutz", query="Brandschutz", scope="buero")
    anna = client(office, "anna").get(f"/api/saved-searches/{x['id']}/results").json()
    ben = client(office, "ben").get(f"/api/saved-searches/{x['id']}/results").json()
    clara = client(office, "clara").get(f"/api/saved-searches/{x['id']}/results").json()
    assert {h["name"] for h in anna["hits"]} == {"Brandschutzkonzept.pdf", "Brandschutz Lohnliste.pdf"}
    assert {h["name"] for h in ben["hits"]} == {"Brandschutzkonzept.pdf"}
    assert {h["name"] for h in clara["hits"]} == {"Brandschutz Lohnliste.pdf"}
    assert ben["saved"]["name"] == "Alles Brandschutz"
    # Type filters are the search page's keys: "word" finds no PDFs, "pdf" does.
    word = save(office, "anna", name="Brandschutz Word", query="Brandschutz", types=["word"], scope="buero")
    assert client(office, "anna").get(f"/api/saved-searches/{word['id']}/results").json()["hits"] == []
    pdf = save(office, "anna", name="Brandschutz PDF", query="Brandschutz", types=["PDF"], scope="buero")
    assert pdf["types"] == ["pdf"]
    assert len(client(office, "anna").get(f"/api/saved-searches/{pdf['id']}/results").json()["hits"]) == 2


def test_who_may_change_and_delete(office):
    opened = str(office["projects"]["open"])
    x = save(office, "anna", name="Büro alt", scope="buero")
    r = client(office, "ben").patch(f"/api/saved-searches/{x['id']}", json={"name": "Gekapert"})
    assert r.status_code == 403
    assert client(office, "ben").get(f"/api/saved-searches/{x['id']}").json()["can_edit"] is False
    # Project Leitung may change a colleague's project search; Lesen may not.
    y = save(office, "anna", name="Seeblick Admin", scope="projekt", project_id=opened)
    r = client(office, "ben").patch(f"/api/saved-searches/{y['id']}", json={"query": "Fluchtweg"})
    assert r.status_code == 200 and r.json()["query"] == "Fluchtweg"
    assert client(office, "dario").delete(f"/api/saved-searches/{y['id']}").status_code == 403
    # Someone else's private search is simply not there.
    z = save(office, "clara", name="Claras eigene")
    assert client(office, "anna").delete(f"/api/saved-searches/{z['id']}").status_code == 404
    assert client(office, "clara").delete(f"/api/saved-searches/{z['id']}").status_code == 204
    assert "Claras eigene" not in names(office, "clara")


def test_moving_a_search_to_another_scope_needs_rights_there(office):
    x = save(office, "ben", name="Bens Entwurf", query="Treppenhaus")
    r = client(office, "ben").patch(f"/api/saved-searches/{x['id']}", json={"scope": "buero"})
    assert r.status_code == 403
    r = client(office, "ben").patch(f"/api/saved-searches/{x['id']}", json={"scope": "gruppe", "group_name": "projekte"})
    assert r.status_code == 200 and r.json()["scope"] == "gruppe"
    assert "Bens Entwurf" in names(office, "dario")


def test_options_list_where_someone_may_save(office):
    ben = client(office, "ben").get("/api/saved-searches/options").json()
    assert ben["buero"] is False and ben["groups"] == ["projekte"]
    assert [p["number"] for p in ben["projects"]] == ["2101"]
    dario = client(office, "dario").get("/api/saved-searches/options").json()
    assert dario["projects"] == []
    anna = client(office, "anna").get("/api/saved-searches/options").json()
    assert anna["buero"] is True and {p["number"] for p in anna["projects"]} == {"2101", "2102"}


def test_unknown_id_and_signed_out(office):
    assert client(office, "ben").get(f"/api/saved-searches/{uuid.uuid4()}").status_code == 404
    from fastapi.testclient import TestClient

    from dossra.app import create_app

    assert TestClient(create_app()).get("/api/saved-searches").status_code == 401


def test_file_types_become_endings():
    from dossra.modules.saved_searches import extensions_for

    assert extensions_for(["pdf", "plan", ".skp"]) == ["pdf", "dwg", "dxf", "skp"]
