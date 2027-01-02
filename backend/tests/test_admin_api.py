"""Admin API for the System pages: sources added at runtime, secrets sealed, connection check before saving, folder
picker. Needs Postgres: set DOSSRA_TEST_DATABASE_URL (e.g. postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test);
skipped otherwise. The tables in that database are dropped and created again."""

from __future__ import annotations

import base64
import os
import uuid
from datetime import UTC, datetime

import pytest
from conftest import reset_database

DB_URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="DOSSRA_TEST_DATABASE_URL not set")

ADMIN = {"email": "admin@test.local", "password": "admin-passwort-1"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", DB_URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DOSSRA_SECRET_KEY", base64.b64encode(os.urandom(32)).decode())
    from fastapi.testclient import TestClient

    from dossra.core import config, crypto, db
    from dossra.core.auth import hash_password
    from dossra.core.models import User
    from dossra.core.schema import migrate

    config.get_settings.cache_clear()
    crypto._key.cache_clear()
    db.reset_engine()
    reset_database(db.get_engine())
    migrate()
    with db.session_scope() as s:
        s.add(User(email=ADMIN["email"], name="Admin", role="admin", nas_groups=[],
                   password_hash=hash_password(ADMIN["password"])))
    from dossra.app import create_app

    c = TestClient(create_app())  # no `with`: workers and scheduler stay off
    assert c.post("/api/auth/login", json=ADMIN).status_code == 200
    yield c
    db.reset_engine()


def test_members_cannot_use_admin_api(client):
    r = client.post("/api/admin/users", json={"email": "m@test.local", "name": "M", "password": "mitglied-pw-1"})
    assert r.status_code == 201
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "m@test.local", "password": "mitglied-pw-1"})
    assert client.get("/api/admin/sources").status_code == 403


def test_smb_source_added_at_runtime_keeps_password_sealed(client):
    body = {"name": "NAS Projekte", "provider_id": "smb.share",
            "settings": {"server": "nas.buero.local", "share": "Projekte", "username": "dossra"},
            "secrets": {"password": "geheim-123"}, "default_groups": ["projekte"]}
    r = client.post("/api/admin/sources", json=body)
    assert r.status_code == 201, r.text
    src = r.json()
    assert "geheim-123" not in r.text
    assert src["secrets"] == [{"key": "password", "label": "Passwort des NAS-Kontos", "set": True}]

    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Source
    with session_scope() as s:
        blob = s.scalar(select(Source.secrets_enc).where(Source.id == uuid.UUID(src["id"])))
    assert b"geheim-123" not in blob

    # An empty password in an edit keeps the stored one.
    r = client.patch(f"/api/admin/sources/{src['id']}", json={"settings": {**body["settings"], "share": "Archiv"},
                                                               "secrets": {"password": ""}})
    assert r.status_code == 200
    assert r.json()["settings"]["share"] == "Archiv" and r.json()["secrets"][0]["set"] is True
    assert "geheim-123" not in client.get("/api/admin/sources").text


def test_missing_password_is_refused(client):
    r = client.post("/api/admin/sources", json={"name": "x", "provider_id": "smb.share",
                                                "settings": {"server": "nas", "share": "P", "username": "u"}})
    assert r.status_code == 422
    assert "Passwort" in r.json()["detail"]


def test_check_before_saving(client, tmp_path):
    folder = tmp_path / "share"
    folder.mkdir()
    ok = client.post("/api/admin/sources/check", json={"provider_id": "local.folder", "settings": {"root_path": str(folder)}})
    assert ok.status_code == 200 and ok.json()["ok"] is True
    bad = client.post("/api/admin/sources/check",
                      json={"provider_id": "local.folder", "settings": {"root_path": str(tmp_path / "fehlt")}})
    assert bad.json()["ok"] is False
    invalid = client.post("/api/admin/sources/check", json={"provider_id": "smb.share", "settings": {"server": "nas"}})
    assert invalid.json()["ok"] is False and "Einstellungen" in invalid.json()["detail"]
    # Unreachable NAS: a clear answer, not a crash.
    down = client.post("/api/admin/sources/check", json={
        "provider_id": "smb.share", "settings": {"server": "127.0.0.1", "port": 1, "share": "P", "username": "u"},
        "secrets": {"password": "pw"}})
    assert down.status_code == 200 and down.json()["ok"] is False


def test_check_uses_stored_password_when_field_left_empty(client):
    src = client.post("/api/admin/sources", json={
        "name": "NAS", "provider_id": "smb.share", "secrets": {"password": "pw"},
        "settings": {"server": "127.0.0.1", "port": 1, "share": "P", "username": "u"}}).json()
    r = client.post("/api/admin/sources/check", json={
        "provider_id": "smb.share", "source_id": src["id"], "secrets": {"password": ""},
        "settings": {"server": "127.0.0.1", "port": 1, "share": "P", "username": "u"}})
    assert r.json()["ok"] is False
    assert "Fehlt" not in (r.json()["detail"] or "")  # the stored password was used; only the connection failed


def test_folders_for_rule_picker(client, tmp_path):
    src = client.post("/api/admin/sources", json={"name": "Demo", "provider_id": "local.folder",
                                                  "settings": {"root_path": str(tmp_path)}}).json()
    from dossra.core.db import session_scope
    from dossra.core.models import Document
    now = datetime.now(UTC)
    with session_scope() as s:
        for rel in ("Projekte/2402/plan.pdf", "Projekte/2402/Fotos/a.jpg", "Projekte/2104/b.pdf", "Office/c.docx", "top.txt"):
            s.add(Document(source_id=uuid.UUID(src["id"]), ref=rel, rel_path=rel, name=rel.rsplit("/", 1)[-1], mtime=now))
    top = client.get(f"/api/admin/sources/{src['id']}/folders").json()
    assert [(f["path"], f["files"]) for f in top] == [("Office", 1), ("Projekte", 3)]
    sub = client.get(f"/api/admin/sources/{src['id']}/folders", params={"parent": "Projekte/"}).json()
    assert [(f["path"], f["name"], f["files"]) for f in sub] == [("Projekte/2104", "2104", 1), ("Projekte/2402", "2402", 2)]


def test_duplicate_source_takes_over_password_and_asks_only_for_what_differs(client):
    body = {"name": "NAS Projekte", "provider_id": "smb.share",
            "settings": {"server": "nas.buero.local", "share": "Projekte", "username": "dossra", "exclude": ["*.tmp"]},
            "secrets": {"password": "geheim-123"}, "default_groups": ["projekte"], "ocr_enabled": False}
    src = client.post("/api/admin/sources", json=body).json()
    assert client.put("/api/admin/rules", json={"source_id": src["id"], "path_prefix": "HR", "groups": []}).status_code < 300

    r = client.post(f"/api/admin/sources/{src['id']}/duplicate",
                    json={"name": "NAS Administration", "settings": {"share": "Administration"}, "sync": False})
    assert r.status_code == 201, r.text
    copy = r.json()
    assert "geheim-123" not in r.text
    assert copy["id"] != src["id"] and copy["name"] == "NAS Administration"
    assert copy["settings"]["share"] == "Administration" and copy["settings"]["server"] == "nas.buero.local"
    assert copy["settings"]["exclude"] == ["*.tmp"] and copy["ocr_enabled"] is False
    assert copy["default_groups"] == ["projekte"] and copy["secrets"][0]["set"] is True
    assert copy["rules"] == 0 and copy["address"] == "smb://nas.buero.local/Administration"

    # The password really came along: a check with the copy's stored secrets does not say it is missing.
    chk = client.post("/api/admin/sources/check", json={"provider_id": "smb.share", "source_id": copy["id"],
                                                       "settings": {**copy["settings"], "server": "127.0.0.1", "port": 1}})
    assert "Fehlt" not in (chk.json()["detail"] or "")

    with_rules = client.post(f"/api/admin/sources/{src['id']}/duplicate",
                             json={"name": "NAS Kopie", "copy_rules": True, "sync": False}).json()
    assert with_rules["rules"] == 1
    bad = client.post(f"/api/admin/sources/{src['id']}/duplicate", json={"name": "x", "settings": {"port": "kein"}})
    assert bad.status_code == 422
    assert client.post(f"/api/admin/sources/{uuid.uuid4()}/duplicate", json={"name": "x"}).status_code == 404


def test_source_detail_has_plain_state_runs_and_next_run(client):
    src = client.post("/api/admin/sources", json={
        "name": "NAS", "provider_id": "smb.share", "secrets": {"password": "pw"},
        "settings": {"server": "nas", "share": "P", "username": "u"}}).json()
    assert src["state_state"] == "never"

    from dossra.core.db import session_scope
    from dossra.core.models import Job, Source
    with session_scope() as s:
        x = s.get(Source, uuid.UUID(src["id"]))
        x.last_status = "Fehler: secret 'password' is not set"
        s.add(Job(kind="sources.sync", dedupe_key=src["id"], status="succeeded",
                  result={"files": 10, "new": 3, "changed": 1, "removed": 0}, finished_at=datetime.now(UTC)))
    d = client.get(f"/api/admin/sources/{src['id']}").json()
    assert d["state_state"] == "error" and d["state_text"] == "Passwort fehlt" and "Passwort" in d["state_hint"]
    assert d["runs"][0]["text"] == "3 neu, 1 geändert" and d["runs"][0]["ok"] is True
    assert "next_run" in d
    client.patch(f"/api/admin/sources/{src['id']}", json={"enabled": False})
    assert client.get(f"/api/admin/sources/{src['id']}").json()["state_state"] == "paused"


def test_nightly_cleanup_deletes_previews_of_files_that_are_gone(client, tmp_path):
    """Deleted on the NAS or source removed: the previews go. Files that still exist keep theirs."""
    from types import SimpleNamespace

    from PIL import Image
    from sqlalchemy import select

    from dossra.core.config import get_settings
    from dossra.core.db import session_scope
    from dossra.core.models import Document
    from dossra.modules import indexing
    from dossra.modules.housekeeping import prune

    me = client.get("/api/auth/me").json()["id"]
    client.patch(f"/api/admin/users/{me}", json={"nas_groups": ["projekte"]})
    client.post("/api/auth/login", json=ADMIN)

    def job(**payload):
        return SimpleNamespace(payload=payload, job_id=uuid.uuid4())

    def add_source(name: str) -> str:
        root = tmp_path / name
        root.mkdir()
        (root / f"{name}.mp4").write_bytes(b"video")
        Image.new("RGB", (50, 50)).save(root / f"{name}.jpg")
        r = client.post("/api/admin/sources", json={"name": name, "provider_id": "local.folder",
                                                    "settings": {"root_path": str(root)}, "default_groups": ["projekte"]})
        assert r.status_code == 201, r.text
        indexing.sync_source(job(source_id=r.json()["id"]))
        return r.json()["id"]

    nas, old = add_source("nas"), add_source("alt")
    with session_scope() as s:
        ids = {name: str(doc_id) for name, doc_id in s.execute(select(Document.name, Document.id))}
    for name, doc_id in ids.items():
        kind = "preview" if name.endswith(".mp4") else "thumb"
        assert client.get(f"/api/files/{doc_id}/{kind}").status_code == 200
    previews = get_settings().data_dir / "previews"
    others = [previews / "notiz.txt", previews / f"{uuid.uuid4()}-notiz.txt"]  # not previews
    for path in others:
        path.write_text("x")

    def left() -> set[str]:
        return {name for name, doc_id in ids.items() if list(previews.glob(f"{doc_id}-*"))}

    assert prune(job())["previews"] == 0
    assert left() == set(ids)

    (tmp_path / "nas" / "nas.mp4").unlink()
    indexing.sync_source(job(source_id=nas))
    assert prune(job())["previews"] == 1
    assert left() == {"nas.jpg", "alt.mp4", "alt.jpg"}

    assert client.delete(f"/api/admin/sources/{old}").status_code == 204
    assert prune(job())["previews"] == 2
    assert left() == {"nas.jpg"}
    assert all(path.exists() for path in others)
