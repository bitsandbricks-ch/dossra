"""Grundlagen API against a real Postgres (needs DOSSRA_TEST_DATABASE_URL): pack counts, full text vs register,
"Zitiert in" with NAS permissions, inline alerts and deadlines. Uses the database setup of test_files_api.py."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import test_files_api as files_api

pytestmark = files_api.pytestmark
env = files_api.env


ENTRIES = [
    {"code": "SIA 265", "edition": "2021", "title": "Holzbau", "publisher": "SIA"},
    {"code": "SR 235.1", "edition": "01.09.2023", "title": "Datenschutzgesetz (DSG)", "publisher": "Fedlex",
     "full_text_url": "https://www.fedlex.admin.ch/eli/cc/2022/491/de"},
    {"code": "ISO 19650-2", "edition": "2018", "title": "BIM: Informationsmanagement", "publisher": "ISO"},
    {"code": "V-2311-04", "edition": "2023", "title": "Werkvertrag Holzbau", "publisher": "Büro", "pack": "vertraege",
     "file_path": "Verträge/Werkvertrag.pdf"},
]


def _setup(env, citing_groups=("projekte",)):
    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage
    from dossra.modules import grundlagen as gl
    from dossra.modules.indexing import push_documents
    from dossra.search.index import reset_index

    reset_index()  # the index is shared by all tests in this process: start empty
    gl._CACHE.clear()
    with session_scope() as s:
        src = s.get(Document, env["konzept"]).source_id
        ids = []
        for i, groups in enumerate(citing_groups):
            d = Document(source_id=src, ref=f"Normen/holz{i}.pdf", rel_path=f"Normen/holz{i}.pdf", name=f"holz{i}.pdf",
                         ext="pdf", size=10, mtime=datetime.now(UTC), groups=[groups], status="indexed", page_count=1)
            s.add(d)
            s.flush()
            s.add(DocumentPage(document_id=d.id, page_no=1, label="1",
                               text="Tragwerk nach SIA 265 Ziffer 3.1 bemessen, Brandschutz VKF."))
            ids.append(d.id)
        s.flush()
        push_documents(s, ids)
    admin = env["as"]("admin_ohne")
    out = {}
    for e in ENTRIES:
        r = admin.post("/api/norms", json=e)
        assert r.status_code == 201, r.text
        out[e["code"]] = r.json()["id"]
    return out


def test_list_has_packs_text_mode_and_counts(env):
    ids = _setup(env)
    data = env["as"]("mit").get("/api/grundlagen").json()
    assert data["total"] == 4
    assert data["packs"] == {"bau_ch": 1, "recht_ch": 1, "technik": 1, "eu_recht": 0, "eigene": 0, "vertraege": 1}
    rows = {r["code"]: r for r in data["rows"]}
    assert [r["code"] for r in data["rows"]] == ["SIA 265", "SR 235.1", "ISO 19650-2", "V-2311-04"]  # by pack
    assert rows["SIA 265"]["text"] == "register" and rows["SR 235.1"]["text"] == "volltext"
    assert rows["ISO 19650-2"]["pack"] == "technik" and rows["V-2311-04"]["text"] == "volltext"
    assert rows["SIA 265"]["cited"] == 1 and rows["SR 235.1"]["cited"] == 0

    only = env["as"]("mit").get("/api/grundlagen", params={"paket": "recht_ch"}).json()
    assert [r["id"] for r in only["rows"]] == [ids["SR 235.1"]] and only["total"] == 4  # counts stay for all packs
    assert data["publishers"] == {"Büro": 1, "Fedlex": 1, "ISO": 1, "SIA": 1}
    by_sia = env["as"]("mit").get("/api/grundlagen", params={"herausgeber": "SIA"}).json()
    assert [r["code"] for r in by_sia["rows"]] == ["SIA 265"] and by_sia["publishers"]["Fedlex"] == 1
    cited = env["as"]("mit").get("/api/grundlagen", params={"zitiert": "ja"}).json()
    assert [r["code"] for r in cited["rows"]] == ["SIA 265"] and cited["packs"]["bau_ch"] == 1


def test_citations_follow_nas_permissions(env):
    ids = _setup(env, citing_groups=("projekte", "leitung"))
    # "mit" is in group projekte: sees one of the two citing files. The admin without NAS groups sees none.
    assert {r["code"]: r["cited"] for r in env["as"]("mit").get("/api/grundlagen").json()["rows"]}["SIA 265"] == 1
    assert {r["code"]: r["cited"] for r in env["as"]("admin_ohne").get("/api/grundlagen").json()["rows"]}["SIA 265"] == 0
    detail = env["as"]("mit").get(f"/api/grundlagen/{ids['SIA 265']}").json()
    assert detail["cited"]["count"] == 1
    assert [(f["file_name"], f["where"]) for f in detail["cited"]["files"]] == [("holz0.pdf", "Ziff. 3.1")]
    assert detail["text"] == "register" and detail["full_text_url"] is None and detail["source"] is None


def test_paid_standards_never_get_a_full_text(env):
    ids = _setup(env)
    admin = env["as"]("admin_ohne")
    r = admin.post("/api/norms", json={"code": "SIA 181", "edition": "2020", "title": "Schallschutz",
                                       "full_text_url": "https://example.org/sia181.pdf"})
    assert r.status_code == 422 and "nur als Register" in r.json()["detail"]
    r = admin.patch(f"/api/norms/{ids['SIA 265']}", json={"file_path": "Normen/SIA265.pdf"})
    assert r.status_code == 422
    assert admin.patch(f"/api/norms/{ids['SR 235.1']}", json={"full_text_url": None}).json()["text"] == "register"


def test_detail_source_editions_and_watch(env):
    ids = _setup(env)
    admin = env["as"]("admin_ohne")
    old = admin.post("/api/norms", json={"code": "SR 235.1", "edition": "1992", "title": "DSG 1992",
                                         "publisher": "Fedlex"}).json()
    admin.patch(f"/api/norms/{old['id']}", json={"status": "ersetzt"})
    from dossra.core.db import session_scope
    from dossra.modules.norms import link_replacements

    with session_scope() as s:
        link_replacements(s)
    d = env["as"]("mit").get(f"/api/grundlagen/{ids['SR 235.1']}").json()
    assert d["source"] == "fedlex.admin.ch" and d["previous"] == "SR 235.1 1992" and d["watched"] is False
    listed = env["as"]("mit").get("/api/grundlagen").json()["rows"]
    assert [r["edition"] for r in listed if r["code"] == "SR 235.1"] == ["01.09.2023"]  # the old edition is hidden
    old_rows = env["as"]("mit").get("/api/grundlagen", params={"status": "ersetzt"}).json()["rows"]
    assert [r["edition"] for r in old_rows] == ["1992"]
    assert d["pack_label"] == "Recht CH"
    env["as"]("admin_ohne").post("/api/watches", json={"name": "DSG", "url": d["full_text_url"], "norm_id": ids["SR 235.1"]})
    assert env["as"]("mit").get(f"/api/grundlagen/{ids['SR 235.1']}").json()["watched"] is True
    # The contract's file is not in the index here: no link to open, still marked as full text.
    c = env["as"]("mit").get(f"/api/grundlagen/{ids['V-2311-04']}").json()
    assert c["text"] == "volltext" and c["file_id"] is None and c["source"] == "Büroablage"
    assert env["as"]("mit").get("/api/grundlagen/00000000-0000-0000-0000-000000000000").status_code == 404


def test_alerts_and_deadlines_show_under_the_title(env):
    ids = _setup(env)
    from dossra.core.db import session_scope
    from dossra.modules import grundlagen as gl
    from dossra.modules.norms import add_alert

    with session_scope() as s:
        add_alert(s, kind="watch_changed", title="Änderung per 01.01.2027 beschlossen", body=None,
                  norm_id=ids["SR 235.1"], dedupe_key="t1")
    soon = date.today() + timedelta(days=20)
    env["as"]("admin_ohne").patch(f"/api/norms/{ids['V-2311-04']}", json={"deadline": soon.isoformat()})
    rows = {r["code"]: r for r in env["as"]("mit").get("/api/grundlagen").json()["rows"]}
    assert rows["SR 235.1"]["note"] == "Änderung per 01.01.2027 beschlossen"
    assert rows["V-2311-04"]["note"].startswith("Frist in 20 Tagen")
    assert rows["SIA 265"]["note"] is None
    with session_scope() as s:
        assert gl.deadline_alerts(s) == 1
        assert gl.deadline_alerts(s) == 0  # once per deadline
