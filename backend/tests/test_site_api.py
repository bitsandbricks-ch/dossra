"""Grundstück tab API against a real Postgres and a fake geo.admin.ch (tests/geo_fake.py). Needs
DOSSRA_TEST_DATABASE_URL (see test_projects_api.py); skipped without it."""

from __future__ import annotations

import os
import uuid

import geo_fake
import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path))
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Project, ProjectMember, User
    from dossra.core.schema import migrate
    from dossra.geo import geoadmin

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    monkeypatch.setattr(geoadmin, "client", lambda: geo_fake.client())

    with session_scope() as s:
        people = {"mit": User(email="mit@example.ch", name="Mit", role="member", nas_groups=["projekte"]),
                  "fremd": User(email="fremd@example.ch", name="Fremd", role="member", nas_groups=["projekte"])}
        s.add_all(people.values())
        pr = Project(number="2205", name="MFH Lindenhof", address="Lindenweg 4", municipality="Oberägeri",
                     canton="ZG", visibility="buero")
        secret = Project(number="2299", name="Geheim", address="Lindenweg 4", municipality="Oberägeri",
                         visibility="mitglieder")
        bare = Project(number="2298", name="Ohne Adresse", visibility="buero")
        s.add_all([pr, secret, bare])
        s.flush()
        s.add(ProjectMember(project_id=pr.id, user_id=people["mit"].id, role="mitarbeit"))
        principals = {k: principal_of(v) for k, v in people.items()}
        ctx = {"project": pr.id, "secret": secret.id, "bare": bare.id, "tmp": tmp_path}

    app = create_app()
    current = {"who": "mit"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    ctx["as"], ctx["principals"] = as_, principals
    yield ctx
    reset_engine()
    get_settings.cache_clear()


def run_fetch_jobs() -> int:
    """Run the queued site.fetch jobs here, as a worker would."""
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.jobs import JobContext
    from dossra.core.models import Job
    from dossra.modules import site

    with session_scope() as s:
        queued = [(j.id, j.payload) for j in s.scalars(select(Job).where(Job.kind == "site.fetch",
                                                                         Job.status == "queued"))]
        for jid, _ in queued:
            s.get(Job, jid).status = "succeeded"
    for jid, payload in queued:
        site.fetch_job(JobContext(job_id=jid, kind="site.fetch", payload=payload, attempt=1, actor_id=None))
    return len(queued)


def test_first_open_fetches_once_and_keeps_the_result(env):
    c = env["as"]("mit")
    url = f"/api/projects/{env['project']}/grundstueck"
    r = c.get(url).json()
    assert r["status"] == "laeuft" and r["query"] == "Lindenweg 4, Oberägeri ZG"
    c.get(url)  # opening again while it runs queues nothing new
    assert run_fetch_jobs() == 1
    r = c.get(url).json()
    assert r["status"] == "fertig" and r["fetched_at"]
    assert r["data"]["zone"]["code"] == "W3" and r["data"]["parcel"]["egrid"] == geo_fake.EGRID
    assert r["search"] == {"zone": "W3", "es": "II", "egrid": geo_fake.EGRID, "parzelle": "1234",
                           "erdbebenzone": "Z1b"}
    assert [b["title"] for b in r["baudaten"]][0] == "Baupreisindex"
    assert run_fetch_jobs() == 0  # stored: no new outbound call
    pic = c.get(f"{url}/karte/zonen")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/png"
    assert c.get(f"{url}/karte/nix").status_code == 404


def test_address_change_fetches_again(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Project

    c = env["as"]("mit")
    url = f"/api/projects/{env['project']}/grundstueck"
    c.get(url)
    run_fetch_jobs()
    with session_scope() as s:
        s.get(Project, env["project"]).address = "Lindenweg 6"
    assert c.get(url).json()["status"] == "laeuft"
    assert run_fetch_jobs() == 1
    assert c.post(f"{url}/aktualisieren").json()["status"] == "laeuft"


def test_unknown_address_is_an_error_not_a_guess(env):
    from dossra.core.db import session_scope
    from dossra.core.jobs import PermanentJobError
    from dossra.core.models import Project

    with session_scope() as s:
        s.get(Project, env["project"]).address = "Nirgendwo 1"
    c = env["as"]("mit")
    url = f"/api/projects/{env['project']}/grundstueck"
    c.get(url)
    with pytest.raises(PermanentJobError):
        run_fetch_jobs()
    r = c.get(url).json()
    assert r["status"] == "fehler" and r["error"] == "Adresse nicht gefunden" and r["data"] is None


def test_oereb_pdf_is_kept_in_dossra(env):
    c = env["as"]("mit")
    url = f"/api/projects/{env['project']}/grundstueck"
    assert c.post(f"{url}/oereb-pdf").status_code == 409  # not loaded yet
    c.get(url)
    run_fetch_jobs()
    r = c.post(f"{url}/oereb-pdf")
    assert r.status_code == 200
    name = r.json()["oereb_pdf"]["name"]
    assert name.startswith(f"OEREB-Auszug_{geo_fake.EGRID}_") and name.endswith(".pdf")
    assert (env["tmp"] / "site" / str(env["project"]) / name).read_bytes() == geo_fake.PDF
    d = c.get(f"{url}/oereb-pdf")
    assert d.status_code == 200 and d.content == geo_fake.PDF
    c.post(f"{url}/oereb-pdf")  # again: still one file
    assert len(list((env["tmp"] / "site" / str(env["project"])).glob("OEREB-Auszug_*.pdf"))) == 1


def test_who_sees_what(env):
    c = env["as"]("fremd")
    assert c.get(f"/api/projects/{env['secret']}/grundstueck").status_code == 404
    assert c.get(f"/api/projects/{env['secret']}/grundstueck/karte/zonen").status_code == 404
    assert c.get(f"/api/projects/{uuid.uuid4()}/grundstueck").status_code == 404
    assert c.get(f"/api/projects/{env['bare']}/grundstueck").json()["status"] == "keine_adresse"
    assert c.post(f"/api/projects/{env['bare']}/grundstueck/aktualisieren").status_code == 409


def test_search_fields_respect_project_visibility(env):
    from dossra.core.db import session_scope
    from dossra.modules import site

    env["as"]("mit").get(f"/api/projects/{env['project']}/grundstueck")
    with session_scope() as s:
        from dossra.core.models import Project
        site.request(s, s.get(Project, env["secret"]))
    run_fetch_jobs()
    with session_scope() as s:
        assert sorted(site.resolve_field(s, env["principals"]["mit"], "zone", "w3")) == ["2205"]
        assert site.resolve_field(s, env["principals"]["mit"], "es", "2") == ["2205"]
        assert site.resolve_field(s, env["principals"]["mit"], "zone", "W2") == []


def test_outbound_off(env, monkeypatch):
    from dossra.core.config import get_settings

    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "false")
    get_settings.cache_clear()
    c = env["as"]("mit")
    assert c.get(f"/api/projects/{env['project']}/grundstueck").json()["status"] == "aus"
    assert run_fetch_jobs() == 0
    assert c.post(f"/api/projects/{env['project']}/grundstueck/aktualisieren").status_code == 503
