"""File details page API against a real Postgres: details, search in the file, preview and download, and the rule
that a file the NAS hides answers 404 everywhere. Needs a throwaway database:
``DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test`` (all tables in it are dropped).
Skipped when the variable is not set. The Word preview test also needs LibreOffice (``soffice``)."""

from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")


def _pdf(path, pages: list[str]) -> None:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    for text in pages:
        c.drawString(72, 720, text)
        c.showPage()
    c.save()


def _dxf(path) -> None:
    import ezdxf

    doc = ezdxf.new()
    doc.modelspace().add_lwpolyline([(0, 0), (5, 0), (5, 4), (0, 4)], close=True)
    doc.modelspace().add_text("Gruppenraum")
    doc.saveas(path)


def _docx(path, text: str) -> None:
    import docx

    d = docx.Document()
    d.add_paragraph(text)
    d.save(str(path))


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
    from dossra.core.models import AuditEvent, Document, DocumentPage, Project, ProjectFolder, Source, User
    from dossra.core.schema import migrate
    from dossra.search.index import reset_index

    get_settings.cache_clear()
    reset_engine()
    reset_index()  # a fresh index in this test's data folder, without files of earlier tests
    reset_database(get_engine())
    migrate()

    share = tmp_path / "share"
    (share / "Projekte/2401_Muster/Plaene").mkdir(parents=True)
    (share / "_Office").mkdir()
    _pdf(share / "Projekte/2401_Muster/Plaene/konzept.pdf", ["Deckblatt", "Holzelementbau mit EI 30", "Holzelementbau Detail"])
    _docx(share / "Projekte/2401_Muster/Plaene/bericht.docx", "Baubeschrieb Holzelementbau")
    _pdf(share / "_Office/lohn.pdf", ["Lohnliste"])
    _dxf(share / "Projekte/2401_Muster/Plaene/grundriss.dxf")
    (share / "Projekte/2401_Muster/Fotos").mkdir(parents=True)
    (share / "Projekte/2401_Muster/Fotos/baustelle.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40)
    (share / "Projekte/2401_Muster/Plaene/modell.ifc").write_text("ISO-10303-21;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")

    with session_scope() as s:
        people = {"mit": User(email="mit@example.ch", name="Mit", role="member", nas_groups=["projekte"]),
                  "admin_ohne": User(email="a@example.ch", name="Admin", role="admin", nas_groups=[])}
        s.add_all(people.values())
        src = Source(name="Demo", provider_id="local.folder", settings={"root_path": str(share)})
        s.add(src)
        s.flush()

        def doc(rel: str, groups: list[str], pages: list[str]) -> Document:
            f = share / rel
            d = Document(source_id=src.id, ref=rel, rel_path=rel, name=f.name, ext=f.suffix[1:], size=f.stat().st_size,
                         mtime=datetime.now(UTC), groups=groups, status="indexed", page_count=len(pages),
                         open_url=f"smb://nas/{rel}")
            s.add(d)
            s.flush()
            s.add_all(DocumentPage(document_id=d.id, page_no=i, label=str(i), text=t) for i, t in enumerate(pages, 1))
            return d

        konzept = doc("Projekte/2401_Muster/Plaene/konzept.pdf", ["projekte"],
                      ["Deckblatt", "Holzelementbau mit EI 30", "Holzelementbau Detail. Holzelementbau"])
        bericht = doc("Projekte/2401_Muster/Plaene/bericht.docx", ["projekte"], ["Baubeschrieb Holzelementbau"])
        lohn = doc("_Office/lohn.pdf", ["leitung"], ["Lohnliste"])
        plan = doc("Projekte/2401_Muster/Plaene/grundriss.dxf", ["projekte"], ["Gruppenraum"])
        model = doc("Projekte/2401_Muster/Plaene/modell.ifc", ["projekte"], ["IfcSpace Gruppenraum"])
        video = doc("Projekte/2401_Muster/Fotos/baustelle.mp4", ["projekte"], ["Dauer: 0:12"])
        pr = Project(number="2401", name="Wohnhaus Muster", phase="Ausführung", visibility="buero")
        s.add(pr)
        s.flush()
        s.add(ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix="Projekte/2401_Muster"))
        principals = {k: principal_of(v) for k, v in people.items()}
        ctx = {"konzept": konzept.id, "bericht": bericht.id, "lohn": lohn.id, "plan": plan.id, "model": model.id,
               "video": video.id, "project": pr.id}

    app = create_app()
    current = {"who": "mit"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    def audit_actions() -> list[str]:
        from sqlalchemy import select

        with session_scope() as s:
            return list(s.scalars(select(AuditEvent.action)))

    ctx["as"] = as_
    ctx["audit"] = audit_actions
    yield ctx
    reset_engine()
    reset_index()
    get_settings.cache_clear()


def test_details_name_project_path_and_reading_status(env):
    r = env["as"]("mit").get(f"/api/files/{env['konzept']}")
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == "konzept.pdf"
    assert d["folder"] == "Projekte/2401_Muster/Plaene"
    assert d["open_url"].startswith("smb://nas/")
    assert d["project"]["number"] == "2401" and d["project"]["phase"] == "Ausführung"
    assert d["source"]["name"] == "Demo"
    assert d["status"] == "indexed" and d["page_count"] == 3
    assert d["preview"] == {"kind": "pdf", "source": "original", "ready": True}


def test_search_in_file_lists_pages_with_counts(env):
    r = env["as"]("mit").get(f"/api/files/{env['konzept']}/search", params={"q": "holzelementbau"}).json()
    assert [(p["no"], p["count"]) for p in r["pages"]] == [(2, 1), (3, 2)]
    assert r["matches"] == 3
    assert "<b>Holzelementbau</b>" in r["pages"][0]["snippet"]
    none = env["as"]("mit").get(f"/api/files/{env['konzept']}/search", params={"q": "Stahlbau"}).json()
    assert none["pages"] == [] and none["matches"] == 0


def test_preview_and_download_of_a_pdf(env):
    c = env["as"]("mit")
    r = c.get(f"/api/files/{env['konzept']}/preview")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    assert r.headers["content-security-policy"] == "sandbox"
    assert r.content.startswith(b"%PDF")
    r = c.get(f"/api/files/{env['konzept']}/download")
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("attachment")
    assert "file.download" in env["audit"]()


def test_hidden_file_is_404_everywhere(env):
    for who in ("mit", "admin_ohne"):  # admins do not bypass the NAS groups
        c = env["as"](who)
        for suffix in ("", "/search?q=lohn", "/preview", "/thumb", "/download"):
            assert c.get(f"/api/files/{env['lohn']}{suffix}").status_code == 404, (who, suffix)
    # An admin without NAS groups does not see the project file either.
    assert env["as"]("admin_ohne").get(f"/api/files/{env['konzept']}/preview").status_code == 404


def test_unknown_file_is_404(env):
    assert env["as"]("mit").get("/api/files/00000000-0000-0000-0000-000000000000").status_code == 404


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice not installed")
def test_word_file_is_converted_to_pdf_and_cached(env):
    c = env["as"]("mit")
    d = c.get(f"/api/files/{env['bericht']}").json()
    assert d["preview"] == {"kind": "pdf", "source": "converted", "ready": False}
    r = c.get(f"/api/files/{env['bericht']}/preview")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    assert c.get(f"/api/files/{env['bericht']}").json()["preview"]["ready"] is True


def test_dxf_is_drawn_as_svg_and_cached(env):
    c = env["as"]("mit")
    assert c.get(f"/api/files/{env['plan']}").json()["preview"] == {"kind": "drawing", "source": None, "ready": False}
    r = c.get(f"/api/files/{env['plan']}/preview")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["content-security-policy"] == "sandbox"
    assert b"<svg" in r.content
    assert c.get(f"/api/files/{env['plan']}").json()["preview"]["ready"] is True


def test_ifc_model_is_sent_for_the_3d_view(env):
    c = env["as"]("mit")
    assert c.get(f"/api/files/{env['model']}").json()["preview"]["kind"] == "model"
    r = c.get(f"/api/files/{env['model']}/preview")
    assert r.status_code == 200
    assert r.content.startswith(b"ISO-10303-21")
    assert env["as"]("admin_ohne").get(f"/api/files/{env['model']}/preview").status_code == 404


def test_video_plays_with_range_requests(env):
    c = env["as"]("mit")
    assert c.get(f"/api/files/{env['video']}").json()["preview"]["kind"] == "video"
    whole = c.get(f"/api/files/{env['video']}/preview")
    assert whole.status_code == 200
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.headers["accept-ranges"] == "bytes"
    part = c.get(f"/api/files/{env['video']}/preview", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.content == whole.content[100:200]
    assert env["as"]("admin_ohne").get(f"/api/files/{env['video']}/preview").status_code == 404


def test_searchable_only_once_text_was_read(env):
    from sqlalchemy import update

    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage

    c = env["as"]("mit")
    assert c.get(f"/api/files/{env['konzept']}").json()["searchable"] is True
    with session_scope() as s:  # a scan whose OCR read nothing
        s.execute(update(DocumentPage).where(DocumentPage.document_id == env["konzept"]).values(text="  "))
    assert c.get(f"/api/files/{env['konzept']}").json()["searchable"] is False
    with session_scope() as s:  # not read yet
        s.execute(update(Document).where(Document.id == env["bericht"]).values(status="pending"))
    assert c.get(f"/api/files/{env['bericht']}").json()["searchable"] is False


def test_small_picture_for_the_result_card(env, monkeypatch):
    import io

    from PIL import Image

    from dossra.modules import files

    c = env["as"]("mit")
    r = c.get(f"/api/files/{env['konzept']}/thumb")
    assert r.status_code == 200, r.text
    image = Image.open(io.BytesIO(r.content))
    assert image.format == "WEBP" and image.height == 336 and image.width < image.height  # a portrait page
    made = []
    draw = files.make_thumb
    monkeypatch.setattr(files, "make_thumb", lambda *a: made.append(1) or draw(*a))
    assert c.get(f"/api/files/{env['konzept']}/thumb").content == r.content and made == []  # from the cache
    assert c.get(f"/api/files/{env['model']}/thumb").status_code == 404
    # Not converted for a result list, only used when there is a preview already.
    assert c.get(f"/api/files/{env['bericht']}/thumb").status_code == 404 and made == []


def test_a_broken_file_is_tried_once(env, monkeypatch):
    from dossra.modules import files

    monkeypatch.setattr("dossra.api.files._read", lambda *a: b"%PDF-1.4 broken")
    c = env["as"]("mit")
    assert c.get(f"/api/files/{env['konzept']}/thumb").status_code == 404
    monkeypatch.setattr(files, "make_thumb", lambda *a: pytest.fail("tried again"))
    assert c.get(f"/api/files/{env['konzept']}/thumb").status_code == 404
