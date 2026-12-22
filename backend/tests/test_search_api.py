"""Search API filters against a real Postgres: the choices for the filter dropdowns show only projects, sources
and years the person can see. Uses the database setup of test_files_api.py (needs DOSSRA_TEST_DATABASE_URL)."""

from __future__ import annotations

from datetime import UTC, datetime

import test_files_api as files_api

pytestmark = files_api.pytestmark
env = files_api.env  # the same database setup as the file page tests


def test_options_list_visible_projects_sources_and_years(env):
    r = env["as"]("mit").get("/api/search/options")
    assert r.status_code == 200
    data = r.json()
    assert [p["number"] for p in data["projects"]] == ["2401"]
    assert [x["name"] for x in data["sources"]] == ["Demo"]
    assert data["years"] == [datetime.now(UTC).year]


def test_options_hide_sources_without_visible_files(env):
    data = env["as"]("admin_ohne").get("/api/search/options").json()
    assert data["sources"] == []
    assert data["years"] == []


def test_search_rejects_a_bad_year(env):
    r = env["as"]("mit").get("/api/search", params={"q": "Holz", "jahr": "abc"})
    assert r.status_code == 200
    assert r.json()["error"]


def test_files_not_read_yet_are_found_by_name_and_marked(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        konzept = s.get(Document, env["konzept"])
        new = Document(source_id=konzept.source_id, ref="Projekte/2401_Muster/Holzelementbau_Offerte.pdf",
                       rel_path="Projekte/2401_Muster/Holzelementbau_Offerte.pdf", name="Holzelementbau_Offerte.pdf",
                       ext="pdf", size=10, mtime=datetime.now(UTC), groups=["projekte"], status="pending")
        s.add(new)
        s.flush()
        push_documents(s, [env["konzept"], env["bericht"]])
        push_documents(s, [new.id], names_only=True)
    hits = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau"}).json()["hits"]
    assert [h["name"] for h in hits][-1] == "Holzelementbau_Offerte.pdf"  # below the files whose text matched
    assert hits[-1]["text_searched"] is False and hits[-1]["text_note"] == "Wird noch gelesen"
    assert all(h["text_searched"] for h in hits[:-1]) and len(hits) == 3


def test_files_gone_from_the_database_are_cleaned_out_of_the_index(env):
    # Mike's lab: "1'000 Treffer" but nothing on the next page. The index still held files whose database rows were
    # gone (deleted, or the database was reset while the index stayed); the API dropped them and showed an empty page.
    from sqlalchemy import delete

    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        push_documents(s, [env["konzept"], env["bericht"]])
    with session_scope() as s:
        s.execute(delete(DocumentPage).where(DocumentPage.document_id == env["konzept"]))
        s.execute(delete(Document).where(Document.id == env["konzept"]))
    client = env["as"]("mit")
    first = client.get("/api/search", params={"q": "Holzelementbau", "limit": 1}).json()
    assert [h["name"] for h in first["hits"]] == ["bericht.docx"]  # the stale file did not take the slot
    again = client.get("/api/search", params={"q": "Holzelementbau"}).json()
    assert again["documents"] == 1  # and it is gone from the counts


def test_overview_counts_sources_whose_last_check_failed(env):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Source

    assert env["as"]("mit").get("/api/overview").json()["source_problems"] == 0
    with session_scope() as s:
        s.scalars(select(Source)).one().last_status = "Fehler: NAS nicht erreichbar"
    data = env["as"]("mit").get("/api/overview").json()
    assert data["sources"] == 1
    assert data["source_problems"] == 1


def test_hits_carry_the_relevance_meter_and_type_counts(env):
    from dossra.core.db import session_scope
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        push_documents(s, [env["konzept"], env["bericht"]])
    data = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau Detail"}).json()
    konzept = next(h for h in data["hits"] if h["name"] == "konzept.pdf")
    assert (konzept["words_found"], konzept["words"]) == (2, 2)  # "beide Begriffe"
    assert konzept["places"] >= 1
    assert data["ext_counts"] == {"pdf": 1}  # AND: only the PDF has both words
    # With a type filter, the counts still show the other types (the tabs offer them).
    narrowed = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau", "typ": "pdf"}).json()
    assert [h["name"] for h in narrowed["hits"]] == ["konzept.pdf"]
    assert narrowed["ext_counts"]["pdf"] == 1 and narrowed["ext_counts"].get("docx", 0) >= 1
    # So does the tab Projekte: its projects do not depend on the type.
    everything = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau"}).json()
    assert narrowed["projects"] == everything["projects"]


def test_newest_first(env):
    from datetime import timedelta

    from dossra.core.db import session_scope
    from dossra.core.models import Document
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        s.get(Document, env["bericht"]).mtime = datetime.now(UTC) + timedelta(days=1)
        push_documents(s, [env["konzept"], env["bericht"]])
    client = env["as"]("mit")
    newest = client.get("/api/search", params={"q": "Holzelementbau", "sort": "neu"}).json()["hits"]
    assert [h["name"] for h in newest] == ["bericht.docx", "konzept.pdf"]
    assert client.get("/api/search", params={"q": "x", "sort": "bogus"}).status_code == 422


def test_projects_with_matches_come_as_cards(env):
    from dossra.core.db import session_scope
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        push_documents(s, [env["konzept"], env["bericht"]])
    data = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau"}).json()
    numbers = {h["project"]["number"] for h in data["hits"] if h["project"]}
    assert numbers and {c["number"] for c in data["projects"]} == numbers
    assert all(c["hits"] >= 1 and c["id"] for c in data["projects"])


def _second_project(env) -> tuple[str, str]:
    """A second source and project with one file, konzept_archiv.pdf. -> (source id, project id)"""
    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage, Project, ProjectFolder, Source
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        archive = Source(name="Archiv", provider_id="local.folder", settings={"root_path": "/archiv"})
        other = Project(number="1901", name="Schulhaus Beispiel", phase="Abschluss", visibility="buero")
        s.add_all([archive, other])
        s.flush()
        s.add(ProjectFolder(project_id=other.id, source_id=archive.id, path_prefix="1901_Schulhaus"))
        rel = "1901_Schulhaus/konzept_archiv.pdf"
        d = Document(source_id=archive.id, ref=rel, rel_path=rel, name="konzept_archiv.pdf", ext="pdf", size=10,
                     mtime=datetime.now(UTC), groups=["projekte"], status="indexed", page_count=1)
        s.add(d)
        s.flush()
        s.add(DocumentPage(document_id=d.id, page_no=1, label="1", text="Holzelementbau im Altbau"))
        s.flush()
        push_documents(s, [env["konzept"], env["bericht"], d.id, env["lohn"]])
        return str(archive.id), str(other.id)


def _found(env, **params) -> dict:
    data = env["as"]("mit").get("/api/search", params={"q": "Holzelementbau", **params}).json()
    c = data["choices"]
    return {"files": data["documents"], "ext": c["ext"], "sources": {x["name"]: x["hits"] for x in c["sources"]},
            "projects": {x["number"]: x["hits"] for x in c["projects"]}}


def test_filter_menus_list_what_the_index_has(env):
    _second_project(env)
    data = env["as"]("mit").get("/api/search/options").json()
    assert data["ext"] == ["docx", "pdf"]
    assert {x["number"]: x["files"] for x in data["projects"]} == {"2401": True, "1901": True}
    nobody = env["as"]("admin_ohne").get("/api/search/options").json()
    assert nobody["ext"] == [] and not any(x["files"] for x in nobody["projects"])


def test_the_type_menu_leaves_out_files_known_by_name_only(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document
    from dossra.modules.indexing import push_documents

    _second_project(env)
    with session_scope() as s:
        source = s.get(Document, env["konzept"]).source_id
        plans = [Document(source_id=source, ref=n, rel_path=n, name=n, ext=n.rsplit(".", 1)[1], size=10,
                          mtime=datetime.now(UTC), groups=["projekte"], status="indexed") for n in ("eg.dwg", "alt.bak")]
        s.add_all(plans)
        s.flush()
        push_documents(s, [d.id for d in plans])
    client = env["as"]("mit")
    assert client.get("/api/search/options").json()["ext"] == ["docx", "pdf"]
    assert [h["name"] for h in client.get("/api/search", params={"q": "typ:dwg"}).json()["hits"]] == ["eg.dwg"]


def test_filter_menus_count_what_was_found(env):
    archive, other = _second_project(env)
    everything = {"files": 3, "ext": {"pdf": 2, "docx": 1}, "sources": {"Archiv": 1, "Demo": 2},
                  "projects": {"1901": 1, "2401": 2}}
    assert _found(env) == everything  # not lohn.pdf, no plans or models
    # A menu ignores its own filter, so another value can be ticked; the other menus follow it.
    assert _found(env, projekt=other) == {"files": 1, "ext": {"pdf": 1}, "sources": {"Archiv": 1},
                                          "projects": {"1901": 1, "2401": 2}}
    assert _found(env, typ="docx") == {"files": 1, "ext": {"pdf": 2, "docx": 1}, "sources": {"Demo": 1},
                                       "projects": {"2401": 1}}
    assert _found(env, quelle=archive)["projects"] == {"1901": 1}
    assert _found(env, projekt=[other, str(env["project"])]) == everything  # several projects at once


def test_filter_menus_name_every_value_when_there_are_too_many_hits_to_count(env, monkeypatch):
    from dossra.search import service

    _second_project(env)
    monkeypatch.setattr(service, "MAX_PAGE_HITS", 1)
    found = _found(env)
    assert found["ext"] == {"pdf": None, "docx": None}
    assert found["sources"] == {"Archiv": None, "Demo": None}
    assert found["projects"] == {"1901": None, "2401": None}
    assert _found(env, typ="docx")["projects"] == {"2401": None}
