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
    assert data["packs"] == {"bau_ch": 1, "recht_ch": 1, "technik": 1, "eu_recht": 0, "audit": 0, "it": 0, "eigene": 0,
                             "vertraege": 1}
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


def _run_loader(norm_id=None):
    import uuid

    from dossra.core.jobs import JobContext
    from dossra.modules import grundlagen as gl
    from dossra.modules.indexing import reindex_norms

    out = gl.load_text_job(JobContext(job_id=uuid.uuid4(), kind="grundlagen.load_text",
                                      payload={"norm_id": norm_id} if norm_id else {}, attempt=1, actor_id=None))
    reindex_norms()
    return out


def test_paid_full_text_follows_the_office_setting(env):
    ids = _setup(env)
    admin = env["as"]("admin_ohne")
    assert admin.get("/api/grundlagen-einstellungen").json() == {"paid_full_text": True}
    # Allowed: the office's own copy can be linked; its text is read only from that copy, never from a web link.
    r = admin.post("/api/norms", json={"code": "SIA 181", "edition": "2020", "title": "Schallschutz",
                                       "full_text_url": "https://example.org/sia181.pdf", "text_indexed": True})
    assert r.status_code == 422 and "eigenen Kopie" in r.json()["detail"]
    r = admin.patch(f"/api/norms/{ids['SIA 265']}", json={"file_path": "Normen/holz0.pdf", "text_indexed": True})
    assert r.status_code == 200 and r.json()["text_status"] == "wartet" and r.json()["paid"] is True
    assert "Eigene Kopie des Büros" in r.json()["licence_note"]
    assert _run_loader() == {"loaded": 1, "failed": 0}
    assert admin.get(f"/api/norms/{ids['SIA 265']}").json()["text"] == "index"

    assert env["as"]("mit").put("/api/grundlagen-einstellungen", json={"paid_full_text": False}).status_code == 403
    admin = env["as"]("admin_ohne")  # one test client: "as" switches who it is
    assert admin.put("/api/grundlagen-einstellungen", json={"paid_full_text": False}).json()["paid_full_text"] is False
    card = admin.get(f"/api/norms/{ids['SIA 265']}").json()
    assert card["text_indexed"] is False and card["text_pages"] == 0 and card["file_path"] == "Normen/holz0.pdf"
    r = admin.patch(f"/api/norms/{ids['ISO 19650-2']}", json={"file_path": "Normen/iso.pdf"})
    assert r.status_code == 422 and "nur als Register" in r.json()["detail"]
    assert admin.patch(f"/api/norms/{ids['SR 235.1']}", json={"full_text_url": None}).json()["text"] == "register"


def test_full_text_from_office_file_is_indexed_with_pages_and_nas_groups(env):
    ids = _setup(env)
    admin = env["as"]("admin_ohne")
    admin.patch(f"/api/norms/{ids['SIA 265']}", json={"file_path": "Normen/holz0.pdf", "text_indexed": True})
    _run_loader(ids["SIA 265"])
    # "mit" (group projekte) may see the file, so the entry is found by a word of its text, with the page.
    found = env["as"]("mit").get("/api/search", params={"q": "Tragwerk"}).json()["norms"]
    assert [(n["code"], n["page"]) for n in found] == [("SIA 265", "1")] and "Tragwerk" in found[0]["snippet"]
    # The admin without NAS groups can't see the file: the text is not searchable for them, the register entry is.
    admin = env["as"]("admin_ohne")
    assert admin.get("/api/search", params={"q": "Tragwerk"}).json()["norms"] == []
    assert [n["code"] for n in env["as"]("admin_ohne").get("/api/search", params={"q": "Holzbau"}).json()["norms"]][:1] \
        == ["SIA 265"]
    # Back to link-only: the text leaves the index, the file link and the licence note stay.
    card = admin.patch(f"/api/norms/{ids['SIA 265']}", json={"text_indexed": False}).json()
    assert card["text"] == "volltext" and card["file_path"] == "Normen/holz0.pdf" and card["licence_note"]
    from dossra.modules.indexing import reindex_norms

    reindex_norms()
    assert env["as"]("mit").get("/api/search", params={"q": "Tragwerk"}).json()["norms"] == []


def test_full_text_from_a_public_link(env):
    import httpx

    ids = _setup(env)
    from dossra.core.db import session_scope
    from dossra.core.models import Norm, NormPage
    from dossra.modules import grundlagen as gl

    page = "<html><body><h1>Flucht- und Rettungswege</h1><p>Fluchtweglänge höchstens 35 m.</p></body></html>"
    client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, text=page, headers={"content-type": "text/html"}) if "vkf" in str(req.url)
        else httpx.Response(404)))
    r = env["as"]("admin_ohne").post("/api/norms", json={
        "code": "VKF-BSR 16-15", "edition": "2015", "title": "Flucht- und Rettungswege", "publisher": "VKF",
        "full_text_url": "https://www.bsvonline.ch/vkf/16-15.html", "text_indexed": True})
    assert r.status_code == 201, r.text
    assert "© VKF" in r.json()["licence_note"]
    with session_scope() as s:
        n = s.get(Norm, r.json()["id"])
        assert gl.load_text(s, n, client) == 1
        assert "35 m" in s.scalars(select_pages(NormPage, n.id)).one().text
        bad = s.get(Norm, ids["SR 235.1"])
        try:
            gl.load_text(s, bad, client)
            raise AssertionError("404 must fail")
        except gl.LoadError as exc:
            assert "HTTP 404" in str(exc)
    from dossra.modules.indexing import reindex_norms

    reindex_norms()
    found = env["as"]("admin_ohne").get("/api/search", params={"q": "Fluchtweglänge"}).json()["norms"]
    assert found and found[0]["code"] == "VKF-BSR 16-15"  # public text: everyone, no NAS group needed


def select_pages(model, norm_id):
    from sqlalchemy import select

    return select(model).where(model.norm_id == norm_id)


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


def test_uploaded_copy_is_stored_indexed_and_can_go_back_to_link_only(env, tmp_path, monkeypatch):
    from test_extract import make_pdf

    from dossra.modules import grundlagen as gl

    monkeypatch.setattr(gl, "upload_path", lambda nid: tmp_path / "grundlagen" / f"{nid}.pdf")
    ids = _setup(env)
    admin = env["as"]("admin_ohne")
    pdf = make_pdf(["Titelblatt", "Holzbau Bemessung der Brettschichtholzträger"])
    r = admin.post(f"/api/norms/{ids['SIA 265']}/datei", files={"file": ("SIA 265 2021.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    card = r.json()
    assert card["upload_name"] == "SIA 265 2021.pdf" and card["text_indexed"] and card["text_status"] == "wartet"
    assert "in Dossra hochgeladen (SIA 265 2021.pdf)" in card["licence_note"]
    assert (tmp_path / "grundlagen" / f"{ids['SIA 265']}.pdf").read_bytes() == pdf
    _run_loader(ids["SIA 265"])
    # The uploaded copy is for the whole office: even the admin without NAS groups finds it, with the page.
    found = env["as"]("admin_ohne").get("/api/search", params={"q": "Brettschichtholzträger"}).json()["norms"]
    assert [(n["code"], n["page"]) for n in found] == [("SIA 265", "S. 2")]
    d = env["as"]("mit").get(f"/api/grundlagen/{ids['SIA 265']}").json()
    assert d["source"] == "Eigene Kopie (hochgeladen)" and d["upload_url"] == f"/api/norms/{ids['SIA 265']}/datei"
    got = env["as"]("mit").get(d["upload_url"])
    assert got.status_code == 200 and got.content == pdf
    # Not a PDF: refused.
    admin = env["as"]("admin_ohne")
    r = admin.post(f"/api/norms/{ids['SIA 265']}/datei", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert r.status_code == 422 and "PDF" in r.json()["detail"]
    # "Nur Link": the text goes, the file stays.
    card = admin.patch(f"/api/norms/{ids['SIA 265']}", json={"text_indexed": False}).json()
    assert card["text_pages"] == 0 and card["upload_name"] == "SIA 265 2021.pdf" and card["text"] == "volltext"
    # Removing the upload deletes the file.
    assert admin.delete(f"/api/norms/{ids['SIA 265']}/datei").json()["upload_name"] is None
    assert not (tmp_path / "grundlagen" / f"{ids['SIA 265']}.pdf").exists()
    # Paid standards switched to register-only: no upload.
    admin.put("/api/grundlagen-einstellungen", json={"paid_full_text": False})
    r = admin.post(f"/api/norms/{ids['SIA 265']}/datei", files={"file": ("a.pdf", pdf, "application/pdf")})
    assert r.status_code == 422 and "nur als Register" in r.json()["detail"]


def test_linked_nas_folder_keeps_each_files_groups(env):
    ids = _setup(env, citing_groups=("projekte", "leitung"))
    admin = env["as"]("admin_ohne")
    r = admin.patch(f"/api/norms/{ids['SIA 265']}", json={"file_path": "Normen", "text_indexed": True})
    assert r.status_code == 200, r.text
    _run_loader(ids["SIA 265"])
    card = env["as"]("admin_ohne").get(f"/api/norms/{ids['SIA 265']}").json()
    assert card["text_status"] == "geladen" and card["text_pages"] == 2
    # "mit" (projekte) sees holz0.pdf only: the folder's text is found, labelled with the file, never holz1's groups.
    found = env["as"]("mit").get("/api/search", params={"q": "Tragwerk"}).json()["norms"]
    assert [(n["code"], n["page"]) for n in found] == [("SIA 265", "holz0.pdf, 1")]
    d = env["as"]("mit").get(f"/api/grundlagen/{ids['SIA 265']}").json()
    assert d["folder"]["path"] == "Normen" and d["folder"]["files"] == 1 and d["file_id"] is None
    assert [(f["name"], f["pages"]) for f in d["text_files"]] == [("holz0.pdf", 1)]  # holz1.pdf is hidden from "mit"
    # The picker lists only what this person may see.
    picks = env["as"]("mit").get("/api/grundlagen-pfade", params={"q": "norm"}).json()
    assert {"path": "Normen", "kind": "ordner", "files": 1} in picks
    assert [x["path"] for x in picks if x["kind"] == "datei"] == ["Normen/holz0.pdf"]


def test_full_text_inline_document_and_pages(env, tmp_path, monkeypatch):
    import httpx
    from test_extract import make_pdf

    from dossra.core.db import session_scope
    from dossra.core.models import Norm
    from dossra.modules import grundlagen as gl

    monkeypatch.setattr(gl, "upload_path", lambda nid: tmp_path / f"{nid}.pdf")
    monkeypatch.setattr(gl, "link_copy_path", lambda nid: tmp_path / f"{nid}-quelle.pdf")
    ids = _setup(env, citing_groups=("projekte", "leitung"))
    pdf = make_pdf(["Flucht- und Rettungswege", "Fluchtweglänge höchstens 35 m"])
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
        200, content=pdf, headers={"content-type": "application/pdf"})))
    r = env["as"]("admin_ohne").post("/api/norms", json={
        "code": "VKF-BSR 16-15", "edition": "2015", "title": "Flucht- und Rettungswege", "publisher": "VKF",
        "full_text_url": "https://services2.vkf.ch/x.pdf/content", "text_indexed": True})
    vkf = r.json()["id"]
    with session_scope() as s:
        gl.load_text(s, s.get(Norm, vkf), client)
    # The linked PDF is kept while indexed and shown inline; its pages are readable by everyone.
    d = env["as"]("mit").get(f"/api/grundlagen/{vkf}").json()
    assert d["document_url"] == f"/api/grundlagen/{vkf}/dokument"
    got = env["as"]("mit").get(d["document_url"])
    assert got.status_code == 200 and got.content == pdf and got.headers["content-type"] == "application/pdf"
    pages = env["as"]("mit").get(f"/api/grundlagen/{vkf}/seiten").json()
    assert pages["total"] == 2 and "35 m" in pages["pages"][1]["text"] and pages["pages"][1]["label"] == "S. 2"
    assert env["as"]("mit").get(f"/api/grundlagen/{vkf}/seiten", params={"von": 2, "anzahl": 1}).json()["pages"][0]["no"] == 2
    # "Nur Link" removes the kept copy too.
    env["as"]("admin_ohne").patch(f"/api/norms/{vkf}", json={"text_indexed": False})
    assert env["as"]("mit").get(f"/api/grundlagen/{vkf}/dokument").status_code == 404
    # A NAS folder: pages from a file the viewer can't see are left out and counted as hidden.
    env["as"]("admin_ohne").patch(f"/api/norms/{ids['SIA 265']}", json={"file_path": "Normen", "text_indexed": True})
    _run_loader(ids["SIA 265"])
    sia = env["as"]("mit").get(f"/api/grundlagen/{ids['SIA 265']}/seiten").json()
    assert sia["total"] == 1 and sia["hidden"] == 1 and sia["pages"][0]["label"] == "holz0.pdf, 1"
