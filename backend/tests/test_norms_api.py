"""The norm register, alerts and watches API, against a real Postgres.

Needs a throwaway database: DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost:5432/dossra_test
Skipped when it is not set. The tables are emptied before each test.
"""

from __future__ import annotations

import os
import uuid

import pytest

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")
# The tests empty every table. Outside CI (GitHub sets CI=true; its Postgres is thrown away after the run), the
# database name must end in _test, so a real database is never wiped by mistake.
if TEST_DB and not os.environ.get("CI") and not TEST_DB.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("DOSSRA_TEST_DATABASE_URL must name a database ending in _test: the tests empty every table.")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "false")
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from dossra.app import create_app
    from dossra.core import auth
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Base, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    migrate()
    with get_engine().begin() as conn:
        names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {names} CASCADE"))
    tokens = {}
    with session_scope() as s:
        for role in ("admin", "member"):
            u = User(email=f"{role}@buero.test", name=role, role=role, nas_groups=[])
            s.add(u)
            s.flush()
            tokens[role] = auth.create_session(s, u)
    app = create_app()  # no `with`: the embedded workers and scheduler stay off

    def client(role: str) -> TestClient:
        c = TestClient(app)
        c.cookies.set("dossra_session", tokens[role])
        return c

    yield client
    reset_engine()
    get_settings.cache_clear()


NORM = {"code": "TEST 901", "edition": "2020", "title": "Testnorm Geländer", "publisher": "TEST", "topics": ["Absturz"],
        "sections": [{"ziffer": "3.1", "titel": "Höhe", "notiz": "Eigene Notiz des Büros"}],
        "viewer_url": "https://example.org/viewer/901"}


def test_register_create_list_detail_and_member_cannot_edit(env):
    admin, member = env("admin"), env("member")
    r = admin.post("/api/norms", json=NORM)
    assert r.status_code == 201, r.text
    nid = r.json()["id"]
    assert admin.post("/api/norms", json=NORM).status_code == 409
    rows = member.get("/api/norms", params={"q": "geländer"}).json()
    assert [x["code"] for x in rows] == ["TEST 901"] and rows[0]["projects"] == 0
    detail = member.get(f"/api/norms/{nid}").json()
    assert detail["sections"][0]["ziffer"] == "3.1" and detail["editions"][0]["edition"] == "2020"
    assert member.patch(f"/api/norms/{nid}", json={"verified": True}).status_code == 403
    assert admin.patch(f"/api/norms/{nid}", json={"verified": True}).json()["verified"] is True
    assert member.get(f"/api/norms/{uuid.uuid4()}").status_code == 404


def test_new_edition_replaces_old_and_alerts_linked_project(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Project, ProjectNorm

    admin, member = env("admin"), env("member")
    nid = admin.post("/api/norms", json=NORM).json()["id"]
    with session_scope() as s:
        p = Project(number="2402", name="Haus am See")
        s.add(p)
        s.flush()
        s.add(ProjectNorm(project_id=p.id, norm_id=uuid.UUID(nid)))
    r = admin.post(f"/api/norms/{nid}/new-edition", json={"edition": "2024", "valid_from": "2024-07-01"})
    assert r.status_code == 201, r.text
    old = member.get(f"/api/norms/{nid}").json()
    assert old["status"] == "ersetzt" and old["replaced_by_id"] == r.json()["id"]
    alerts = member.get("/api/alerts").json()
    assert len(alerts) == 1 and alerts[0]["kind"] == "norm_replaced" and "TEST 901:2024" in alerts[0]["title"]
    assert member.get("/api/alerts", params={"kind": "watch_changed"}).json() == []
    assert member.get("/api/alerts", params={"norm_id": nid}).json()[0]["id"] == alerts[0]["id"]
    aid = alerts[0]["id"]
    assert member.post(f"/api/alerts/{aid}/resolve").status_code == 403  # not the project lead
    assert admin.post(f"/api/alerts/{aid}/resolve").json() == {"ok": True}
    assert member.get("/api/alerts").json() == []
    assert member.get("/api/alerts", params={"open_only": "false"}).json()[0]["resolved"]


def test_csv_import(env):
    admin = env("admin")
    csv = ("code,edition,title,publisher,status,viewer_url,topics,keywords\n"
           "TEST 902,2019,Testnorm Treppen,TEST,ungeprüft,,Treppen;Absturz,Stufe\n")
    r = admin.post("/api/norms/import", files={"file": ("register.csv", csv.encode(), "text/csv")})
    assert r.json() == {"imported": 1}
    row = admin.get("/api/norms").json()[0]
    assert row["status"] == "gültig" and row["verified"] is False and row["topics"] == ["Treppen", "Absturz"]
    member = env("member")
    assert member.post("/api/norms/import", files={"file": ("x.csv", csv.encode(), "text/csv")}).status_code == 403


def test_watches_add_pause_rename_check_delete(env):
    admin, member = env("admin"), env("member")
    wid = admin.post("/api/watches", json={"name": "VKF Brandschutz", "url": "https://example.org/vkf"}).json()["id"]
    assert member.post("/api/watches", json={"name": "x", "url": "https://example.org"}).status_code == 403
    assert admin.patch(f"/api/watches/{wid}", json={"enabled": False, "name": "VKF"}).json() == {"ok": True}
    w = member.get("/api/watches").json()[0]
    assert w["enabled"] is False and w["name"] == "VKF"
    assert member.patch(f"/api/watches/{wid}", json={"enabled": True}).status_code == 403
    assert admin.post("/api/watches/check").status_code == 202
    assert admin.delete(f"/api/watches/{wid}").status_code == 204
    assert member.get("/api/watches").json() == []
