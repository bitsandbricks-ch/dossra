"""System › Datenquellen › Inhalt (Idee 5): counts, tree with problem counts, file states in plain German, and the
admin's own NAS groups. Needs Postgres (DOSSRA_TEST_DATABASE_URL), skipped otherwise."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from test_admin_api import ADMIN, client  # noqa: F401 - the fixture

from dossra.api.admin_content import state_of
from dossra.core.models import Document

DB_URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")


def _doc(sid, path, status="indexed", pages=3, error=None, ocr=False, groups=("projekte",), days=1):
    name = path.rsplit("/", 1)[-1]
    return Document(source_id=sid, ref=path, rel_path=path, name=name, ext=name.rsplit(".", 1)[-1].lower(), size=1000,
                    mtime=datetime.now(UTC) - timedelta(days=days), status=status, page_count=pages, error=error,
                    ocr_used=ocr, groups=list(groups))


def test_states_in_plain_german():
    assert state_of(_doc(None, "a.pdf"))["label"] == "Im Index"
    assert state_of(_doc(None, "a.pdf", ocr=True))["label"] == "Im Index · OCR"
    assert state_of(_doc(None, "a.pdf", status="pending"))["state"] == "waiting"
    def problem(error):
        return state_of(_doc(None, "a.pdf", status="error", error=error))["label"]

    assert problem("Datei ist mit Passwort geschützt") == "Passwortgeschützt"
    assert problem("PdfReadError: EOF marker not found") == "Datei beschädigt"
    nas = state_of(_doc(None, "a.pdf", status="error", error="Lesen fehlgeschlagen: secret 'password' is not set"))
    assert nas["label"] == "NAS-Fehler beim Lesen" and "Passwort" in nas["detail"]
    assert state_of(_doc(None, "a.pdf", pages=0))["label"] == "Kein Text gefunden"
    dwg = state_of(_doc(None, "a.dwg", pages=0, error="DWG-Inhalt wird nicht gelesen"))
    assert dwg["detail"] == "DWG-Inhalt wird nicht gelesen"


@pytest.mark.skipif(not DB_URL, reason="DOSSRA_TEST_DATABASE_URL not set")
def test_content_counts_tree_and_filters(client):  # noqa: F811
    client.patch("/api/admin/users/" + client.get("/api/auth/me").json()["id"], json={"nas_groups": ["projekte"]})
    client.post("/api/auth/login", json=ADMIN)
    sid = client.post("/api/admin/sources", json={"name": "NAS", "provider_id": "local.folder",
                                                  "settings": {"root_path": "/srv/nas"}}).json()["id"]
    from dossra.core.db import session_scope
    with session_scope() as s:
        u = uuid.UUID(sid)
        s.add_all([
            _doc(u, "2205/Plaene/A.pdf"), _doc(u, "2205/Plaene/B.pdf", status="error", error="beschädigt"),
            _doc(u, "2205/Baubeschrieb.docx", status="pending", pages=0), _doc(u, "2205/Modell.dwg", pages=0, days=400),
            _doc(u, "Liesmich.txt"), _doc(u, "HR/Lohn.xlsx", groups=("leitung",)),
        ])
    r = client.get(f"/api/admin/sources/{sid}/content").json()
    assert r["totals"] == {"files": 5, "indexed": 2, "waiting": 1, "names": 1, "problems": 1, "folders": 2, "hidden": 1}
    assert [f["name"] for f in r["levels"][0]["folders"]] == ["2205"]  # HR is not the admin's: not even its name
    assert r["levels"][0]["folders"][0]["problems"] == 1
    assert [f["name"] for f in r["files"]] == ["Liesmich.txt"]

    r = client.get(f"/api/admin/sources/{sid}/content", params={"pfad": "2205"}).json()
    assert [f["name"] for f in r["files"]] == ["Baubeschrieb.docx", "Modell.dwg"]
    assert [lv["path"] for lv in r["levels"]] == ["", "2205"]
    r = client.get(f"/api/admin/sources/{sid}/content", params={"pfad": "2205/Plaene", "zustand": "probleme"}).json()
    assert [(f["name"], f["label"]) for f in r["files"]] == [("B.pdf", "Datei beschädigt")]
    r = client.get(f"/api/admin/sources/{sid}/content", params={"pfad": "2205", "geaendert": 30}).json()
    assert [(f["folder"], f["name"]) for f in r["files"]] == [("", "Baubeschrieb.docx"), ("Plaene", "A.pdf"), ("Plaene", "B.pdf")]
    r = client.get(f"/api/admin/sources/{sid}/content", params={"zustand": "probleme"}).json()
    assert [(f["folder"], f["name"]) for f in r["files"]] == [("2205/Plaene", "B.pdf")]  # every problem below, with its folder
    r = client.get(f"/api/admin/sources/{sid}/content", params={"pfad": "2205", "typ": "dwg", "name": "mod"}).json()
    assert [f["name"] for f in r["files"]] == ["Modell.dwg"]
    assert client.get(f"/api/admin/sources/{uuid.uuid4()}/content").status_code == 404
