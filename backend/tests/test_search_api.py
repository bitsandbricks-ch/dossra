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
