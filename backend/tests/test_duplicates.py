"""System › Doppelte Dateien against a real Postgres: content hashes while indexing and in the backfill job, groups
with original and copies, filters, the Excel list, and the NAS rule (a copy a person can't see is not shown or
counted). Needs DOSSRA_TEST_DATABASE_URL (all tables in it are dropped); skipped without it."""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

PLAN = b"%PDF-1.4 not really a pdf, but the same bytes in three places" * 1000
NOTE = b"Sitzung 12: Fenster bestellen\n"
OLD = datetime(2019, 3, 4, 10, 0, tzinfo=UTC)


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
    from dossra.core.models import Document, Project, ProjectFolder, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()

    share = tmp_path / "share"
    files = {
        "Projekte/2401_Muster/Plaene/plan.pdf": (PLAN, OLD, ["projekte"]),
        "Archiv/2019/plan Kopie.pdf": (PLAN, OLD + timedelta(days=40), ["projekte"]),
        "_Office/plan.pdf": (PLAN, OLD + timedelta(days=90), ["leitung"]),
        "Projekte/2401_Muster/notiz.txt": (NOTE, OLD, ["projekte"]),
        "Projekte/2402_Beispiel/notiz.txt": (NOTE, OLD + timedelta(days=1), ["projekte"]),
        "Projekte/2402_Beispiel/modell.pln": (b"PLN" * 5000, OLD, ["projekte"]),  # not extracted, still hashed
        "Projekte/2402_Beispiel/leer.txt": (b"", OLD, ["projekte"]),
        "Projekte/2402_Beispiel/auch leer.txt": (b"", OLD, ["projekte"]),
    }
    with session_scope() as s:
        people = {"admin": User(email="a@example.ch", name="Admin", role="admin", nas_groups=["projekte"]),
                  "chef": User(email="c@example.ch", name="Chef", role="admin", nas_groups=["projekte", "leitung"]),
                  "mit": User(email="m@example.ch", name="Mit", role="member", nas_groups=["projekte"])}
        s.add_all(people.values())
        src = Source(name="NAS", provider_id="local.folder", settings={"root_path": str(share)})
        s.add(src)
        s.flush()
        ids = {}
        for rel, (data, mtime, groups) in files.items():
            f = share / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            d = Document(source_id=src.id, ref=rel, rel_path=rel, name=f.name, ext=f.suffix[1:], size=len(data),
                         mtime=mtime, groups=groups, status="pending")
            s.add(d)
            s.flush()
            ids[rel] = d.id
        for number, folder in (("2401", "Projekte/2401_Muster"), ("2402", "Projekte/2402_Beispiel")):
            pr = Project(number=number, name=f"Projekt {number}", visibility="buero")
            s.add(pr)
            s.flush()
            s.add(ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix=folder))
            ids[number] = pr.id
        ids["source"] = src.id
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


def _index_all(env) -> None:
    from dossra.modules.indexing import _process_one

    for key, doc_id in env.items():
        if "/" in key:
            _process_one(doc_id, False)


def _hashes(env) -> dict[str, str | None]:
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    with session_scope() as s:
        return {k: s.get(Document, v).sha256 for k, v in env.items() if "/" in k}


def test_indexing_stores_the_content_hash_also_for_files_it_does_not_extract(env):
    _index_all(env)
    h = _hashes(env)
    assert h["Projekte/2401_Muster/Plaene/plan.pdf"] == hashlib.sha256(PLAN).hexdigest()
    assert h["Projekte/2402_Beispiel/modell.pln"] == hashlib.sha256(b"PLN" * 5000).hexdigest()
    assert h["Projekte/2401_Muster/notiz.txt"] == h["Projekte/2402_Beispiel/notiz.txt"]


def test_too_large_files_are_marked_not_hashed(env, monkeypatch):
    from dossra.core.config import get_settings
    from dossra.core.models import NO_HASH

    monkeypatch.setenv("DOSSRA_HASH_MAX_MB", "0")
    monkeypatch.setenv("DOSSRA_EXTRACT_MAX_MB", "0")
    get_settings.cache_clear()
    _index_all(env)
    assert _hashes(env)["Projekte/2402_Beispiel/modell.pln"] == NO_HASH


def test_backfill_job_hashes_files_indexed_before_hashes_existed(env):
    from sqlalchemy import update

    from dossra.core.db import session_scope
    from dossra.core.jobs import JobContext
    from dossra.core.models import Document
    from dossra.modules.indexing import hash_missing

    with session_scope() as s:
        s.execute(update(Document).values(status="indexed", sha256=None))
    result = hash_missing(JobContext(job_id=uuid.uuid4(), kind="index.hash_missing", payload={}, attempt=1,
                                     actor_id=None))
    assert result == {"hashed": 6, "more": False}  # the two empty files have nothing to compare
    assert _hashes(env)["Archiv/2019/plan Kopie.pdf"] == hashlib.sha256(PLAN).hexdigest()
    assert env["as"]("admin").get("/api/admin/duplicates").json()["missing_hash"] == 0


def test_groups_show_original_copies_and_wasted_space(env):
    _index_all(env)
    data = env["as"]("admin").get("/api/admin/duplicates").json()
    plan, note = data["groups"]
    assert plan["name"] == "plan.pdf" and plan["count"] == 2  # _Office/plan.pdf is hidden from this admin
    assert plan["wasted"] == len(PLAN)
    assert [(f["path"], f["original"]) for f in plan["files"]] == [
        ("Projekte/2401_Muster/Plaene/plan.pdf", True), ("Archiv/2019/plan Kopie.pdf", False)]
    assert note["count"] == 2 and note["wasted"] == len(NOTE)
    t = data["totals"]
    assert t == {"groups": 2, "extra_files": 2, "wasted": len(PLAN) + len(NOTE),
                 "archive": t["archive"], "share": pytest.approx((len(PLAN) + len(NOTE)) / t["archive"])}
    assert t["archive"] == 2 * len(PLAN) + 2 * len(NOTE) + 15000  # only what this person can see
    assert data["missing_hash"] == 0
    assert data["options"]["types"] == ["pdf", "txt"]
    assert [p["number"] for p in data["options"]["projects"]] == ["2402", "2401"]


def test_a_copy_the_nas_hides_is_neither_listed_nor_counted(env):
    _index_all(env)
    plan = env["as"]("chef").get("/api/admin/duplicates").json()["groups"][0]
    assert plan["count"] == 3 and plan["wasted"] == 2 * len(PLAN)
    assert plan["files"][-1]["path"] == "_Office/plan.pdf"


def test_filters_size_type_project_and_sort(env):
    _index_all(env)
    c = env["as"]("admin")

    def names(**params) -> list[str]:
        return [g["files"][0]["path"] for g in c.get("/api/admin/duplicates", params=params).json()["groups"]]

    assert names(min_mb=0.01) == ["Projekte/2401_Muster/Plaene/plan.pdf"]
    assert names(typ="txt") == ["Projekte/2401_Muster/notiz.txt"]
    assert names(projekt=str(env["2402"])) == ["Projekte/2401_Muster/notiz.txt"]  # one copy is in 2402
    assert names(sort="name") == ["Projekte/2401_Muster/notiz.txt", "Projekte/2401_Muster/Plaene/plan.pdf"]
    assert names(source=str(uuid.uuid4())) == []
    assert c.get("/api/admin/duplicates", params={"sort": "gross"}).status_code == 422


def test_excel_list_has_one_row_per_file(env):
    _index_all(env)
    r = env["as"]("admin").get("/api/admin/duplicates.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("Gruppe;Rolle;Quelle;Pfad")
    assert lines[1].split(";")[:4] == ["1", "Original", "NAS", "Projekte/2401_Muster/Plaene/plan.pdf"]
    assert len(lines) == 5


def test_only_admins_and_nothing_is_deleted(env):
    _index_all(env)
    assert env["as"]("mit").get("/api/admin/duplicates").status_code == 403
    r = env["as"]("admin").post("/api/admin/duplicates/hash")
    assert r.status_code == 200 and r.json()["queued"] is True
    # The page has no way to delete: no DELETE route under /duplicates.
    assert env["as"]("admin").delete("/api/admin/duplicates").status_code == 405


def test_files_indexed_before_facts_existed_get_their_facts_without_ocr(env):
    from sqlalchemy import update

    from dossra.core.db import session_scope
    from dossra.core.jobs import JobContext
    from dossra.core.models import Document
    from dossra.extract.meta import FACTS_VERSION
    from dossra.modules.indexing import read_facts

    _index_all(env)
    with session_scope() as s:
        s.execute(update(Document).values(meta={}, status="indexed"))  # as process_pending leaves them
    result = read_facts(JobContext(job_id=uuid.uuid4(), kind="index.read_facts", payload={}, attempt=1,
                                   actor_id=None))
    assert result["more"] is False and result["files"] >= 2
    with session_scope() as s:
        note = s.get(Document, env["Projekte/2401_Muster/notiz.txt"])
        assert note.meta["v"] == FACTS_VERSION and note.meta["words"] == 3
    again = read_facts(JobContext(job_id=uuid.uuid4(), kind="index.read_facts", payload={}, attempt=1,
                                  actor_id=None))
    assert again == {"files": 0, "more": False}  # read once only


# ── Search: one hit per content ("N Kopien") ─────────────────────────────────


def _index_for_search(env) -> None:
    from dossra.core.db import session_scope
    from dossra.modules.indexing import push_documents

    _index_all(env)
    with session_scope() as s:
        push_documents(s, [v for k, v in env.items() if "/" in k])


def _search(env, who: str, **params) -> dict:
    return env["as"](who).get("/api/search", params=params).json()


def test_search_folds_identical_files_into_the_oldest(env):
    _index_for_search(env)
    data = _search(env, "mit", q="notiz")
    assert [h["path"] for h in data["hits"]] == ["Projekte/2401_Muster/notiz.txt"]
    assert data["hits"][0]["copies"] == [{"id": str(env["Projekte/2402_Beispiel/notiz.txt"]), "name": "notiz.txt",
                                          "path": "Projekte/2402_Beispiel/notiz.txt", "source": "NAS"}]
    assert data["documents"] == 1 and data["ext_counts"] == {"txt": 1}
    # Each project has the file, so each counts it: the same number its filter shows.
    assert {c["number"]: c["hits"] for c in data["projects"]} == {"2401": 1, "2402": 1}
    assert {c["number"]: c["hits"] for c in data["choices"]["projects"]} == {"2401": 1, "2402": 1}
    assert data["choices"]["ext"] == {"txt": 1} and data["choices"]["sources"][0]["hits"] == 1
    # Counted over all types while a type is chosen, also once per content.
    assert _search(env, "mit", q="notiz", typ="txt")["ext_counts"] == {"txt": 1}


def test_search_lists_only_copies_the_person_may_see(env):
    _index_for_search(env)
    mine = _search(env, "mit", q="plan", typ="pdf")["hits"]
    assert [(h["path"], [c["path"] for c in h["copies"]]) for h in mine] == [
        ("Projekte/2401_Muster/Plaene/plan.pdf", ["Archiv/2019/plan Kopie.pdf"])]
    boss = _search(env, "chef", q="plan", typ="pdf")["hits"]
    assert [[c["path"] for c in h["copies"]] for h in boss] == [["Archiv/2019/plan Kopie.pdf", "_Office/plan.pdf"]]


def test_a_visible_copy_shows_when_the_original_is_hidden(env):
    """Also when the index still has the original's old groups: the database decides."""
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _index_for_search(env)
    with session_scope() as s:
        s.get(Document, env["Projekte/2401_Muster/notiz.txt"]).groups = ["leitung"]
    hits = _search(env, "mit", q="notiz")["hits"]
    assert [(h["path"], h["copies"]) for h in hits] == [("Projekte/2402_Beispiel/notiz.txt", [])]


def test_search_folds_only_files_that_match(env):
    _index_for_search(env)
    hits = _search(env, "mit", q="notiz", projekt=str(env["2402"]))["hits"]
    assert [(h["path"], h["copies"]) for h in hits] == [("Projekte/2402_Beispiel/notiz.txt", [])]


def test_search_with_every_copy_and_without_hashes(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _index_for_search(env)
    data = _search(env, "mit", q="notiz", kopien="true")
    assert len(data["hits"]) == data["documents"] == 2 and all(h["copies"] == [] for h in data["hits"])
    empty = _search(env, "mit", q="leer")
    assert empty["documents"] == 2  # empty files are not copies of each other
    with session_scope() as s:
        s.get(Document, env["Projekte/2401_Muster/notiz.txt"]).sha256 = None  # not hashed yet
    assert _search(env, "mit", q="notiz")["documents"] == 2
