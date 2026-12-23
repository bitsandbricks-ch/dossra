"""Licence keys: format, signature, states, the issuing tool, installing, and the indexing gate (docs/licensing.md).

The first part needs nothing. The database part needs Postgres (DOSSRA_TEST_DATABASE_URL, see test_saved_searches.py).
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import reset_database

from dossra.core import licence
from dossra.core.licence import LicenceError, LicencePayload, TrustedKey, evaluate, verify
from dossra.core.signing import PrivateKey

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
ISSUER = PrivateKey.generate()
DEV_ISSUER = PrivateKey.generate()
STRANGER = PrivateKey.generate()
TRUST = [TrustedKey(ISSUER.public(), dev=False, comment="test"), TrustedKey(DEV_ISSUER.public(), dev=True, comment="dev")]


def payload(**over) -> dict:
    p = {"format": "dossra-licence/1", "licence_id": f"DXL-TEST-{uuid.uuid4().hex[:6]}",
         "issued_at": (NOW - timedelta(days=10)).isoformat(), "not_before": (NOW - timedelta(days=10)).isoformat(),
         "expires_at": (NOW + timedelta(days=355)).isoformat(), "licensee": {"name": "Muster Architektur AG"}}
    return p | over


def key(signer: PrivateKey = ISSUER, **over) -> str:
    return licence.encode(payload(**over), signer)


# --- format and signature ---------------------------------------------------------------------------------------

def test_roundtrip():
    v = verify(key(limits={"users": 15}), TRUST, allow_dev=False)
    assert v.payload.licensee.name == "Muster Architektur AG"
    assert v.payload.limits.users == 15
    assert v.key_id == ISSUER.public().kid and not v.dev_key


def test_survives_email_reformatting():
    text = key()
    mangled = "\r\n  ".join(text.splitlines()) + "\n\n"
    assert verify(mangled, TRUST, allow_dev=False)


def test_unknown_issuer_refused():
    with pytest.raises(LicenceError, match="vertrauenswürdigen"):
        verify(key(STRANGER), TRUST, allow_dev=False)


def test_dev_key_only_in_development():
    with pytest.raises(LicenceError, match="vertrauenswürdigen"):
        verify(key(DEV_ISSUER), TRUST, allow_dev=False)
    assert verify(key(DEV_ISSUER), TRUST, allow_dev=True).dev_key


def test_tampered_payload_refused():
    lines = key().strip().splitlines()
    env = json.loads(base64.b64decode("".join(lines[1:-1])))
    p = json.loads(base64.b64decode(env["payload"]))
    p["expires_at"] = (NOW + timedelta(days=9999)).isoformat()
    env["payload"] = base64.b64encode(json.dumps(p).encode()).decode()
    body = base64.b64encode(json.dumps(env).encode()).decode()
    with pytest.raises(LicenceError, match="Signatur"):
        verify("\n".join([licence.BEGIN, body, licence.END]), TRUST, allow_dev=False)


@pytest.mark.parametrize("text", ["", "hello", f"{licence.BEGIN}\n!!!\n{licence.END}", "x" * (licence.MAX_TEXT + 1)])
def test_garbage_refused(text):
    with pytest.raises(LicenceError):
        verify(text, TRUST, allow_dev=True)


def test_unknown_fields_refused_when_signing():
    with pytest.raises(ValueError):
        key(features=["ai"])


# --- states -----------------------------------------------------------------------------------------------------

def p(**over) -> LicencePayload:
    return LicencePayload.model_validate(payload(**over))


def test_no_licence_in_production_pauses_indexing():
    st = evaluate(None, NOW, env="production")
    assert st.state == "missing" and not st.indexing
    assert "Suche läuft weiter" in st.warnings[0]


def test_no_licence_in_lab_and_development_indexes():
    lab = evaluate(None, NOW, env="lab")
    assert lab.state == "lab" and lab.indexing and lab.lab and lab.warnings == [licence.LAB_WARNING]
    dev = evaluate(None, NOW, env="development")
    assert dev.state == "development" and dev.indexing and not dev.warnings


@pytest.mark.parametrize(("expires_in", "state", "indexing"), [
    (timedelta(days=200), "valid", True),
    (timedelta(days=10), "expiring", True),
    (timedelta(days=-5), "grace", True),
    (timedelta(days=-31), "expired", False),
])
def test_states_over_time(expires_in, state, indexing):
    st = evaluate(p(expires_at=(NOW + expires_in).isoformat(), not_before=(NOW - timedelta(days=400)).isoformat()),
                  NOW, env="production")
    assert (st.state, st.indexing) == (state, indexing)
    assert bool(st.warnings) == (state != "valid")


def test_not_yet_valid():
    st = evaluate(p(not_before=(NOW + timedelta(days=3)).isoformat()), NOW, env="production")
    assert st.state == "not_yet_valid" and not st.indexing


def test_invalid_stored_licence_pauses_indexing_even_in_lab():
    st = evaluate(None, NOW, env="lab", invalid_reason="Signatur ungültig")
    assert st.state == "invalid" and not st.indexing


def test_lab_with_licence_keeps_banner():
    st = evaluate(p(), NOW, env="lab")
    assert st.state == "valid" and st.lab and st.warnings == [licence.LAB_WARNING]


def test_evaluation_licence_warns():
    assert any("Testlizenz" in w for w in evaluate(p(evaluation=True), NOW, env="production").warnings)


def test_soft_limits_warn_admins_only():
    st = evaluate(p(limits={"users": 2}), NOW, env="production")
    full = st.as_dict(full=True, usage={"users": 3, "sources": 1})
    assert any("3 von 2" in w for w in full["warnings"]) and full["indexing"]
    short = st.as_dict(full=False)
    assert "licence" not in short and not short["warnings"]


# --- the issuing tool -------------------------------------------------------------------------------------------

TOOL = Path(__file__).resolve().parents[2] / "tools" / "licensing" / "dossra_licence.py"


def test_issuing_tool_roundtrip(tmp_path):
    env = {**os.environ, "DOSSRA_LICENCE_PASSPHRASE": "a long test passphrase"}
    run = lambda *a: subprocess.run([sys.executable, str(TOOL), *a], env=env, capture_output=True, text=True,  # noqa: E731
                                    check=True).stdout
    keyfile = tmp_path / "issuer.key"
    out = run("keygen", "--out", str(keyfile), "--dev")
    entry = json.loads(out[out.index("{"):])
    trust = tmp_path / "trust.json"
    trust.write_text(json.dumps({"keys": [entry]}))
    lic = tmp_path / "muster.licence"
    run("issue", "--key", str(keyfile), "--licensee", "Muster Architektur AG", "--days", "30", "--users", "15",
        "--out", str(lic))
    shown = json.loads(run("inspect", str(lic), "--trust", str(trust)))
    assert shown["licensee"]["name"] == "Muster Architektur AG" and shown["limits"]["users"] == 15 and shown["dev_key"]
    assert (tmp_path / "issuer.issued.jsonl").read_text().count("\n") == 1
    assert "sealed_seeds" in keyfile.read_text() and oct(keyfile.stat().st_mode)[-3:] == "600"


def test_shipped_trust_file_is_readable():
    assert isinstance(licence.load_trust(), list)


# --- database: installing and the indexing gate -----------------------------------------------------------------

TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
db = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")


@pytest.fixture
def office(tmp_path, monkeypatch):
    """A fresh database as a production install, with an admin and a member, and the test issuers trusted."""
    monkeypatch.setenv("DOSSRA_DATABASE_URL", TEST_DB)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DOSSRA_EMBEDDED_WORKERS", "0")
    monkeypatch.setenv("DOSSRA_EMBEDDED_SCHEDULER", "false")
    monkeypatch.setenv("DOSSRA_ENV", "production")
    from dossra.core import auth
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import ROLE_ADMIN, Source, User
    from dossra.core.schema import migrate
    from dossra.modules import licence as mod
    from dossra.search.index import reset_index

    get_settings.cache_clear()
    reset_engine()
    reset_index()
    reset_database(get_engine())
    migrate()
    mod.set_trust_for_tests(TRUST)
    with session_scope() as s:
        anna = User(email="anna@example.ch", name="Anna Admin", role=ROLE_ADMIN, nas_groups=["projekte"])
        ben = User(email="ben@example.ch", name="Ben Beispiel", nas_groups=["projekte"])
        src = Source(name="Demo", provider_id="local.folder", settings={"path": str(tmp_path)}, default_groups=["*"])
        s.add_all([anna, ben, src])
        s.flush()
        tokens = {"anna": auth.create_session(s, anna), "ben": auth.create_session(s, ben)}
        sid = src.id
    yield {"tokens": tokens, "source": sid}
    mod.set_trust_for_tests(None)
    monkeypatch.setenv("DOSSRA_ENV", "development")
    get_settings.cache_clear()
    reset_index()


def client(office, who):
    from fastapi.testclient import TestClient

    from dossra.app import create_app

    c = TestClient(create_app())
    c.cookies.set("dossra_session", office["tokens"][who])
    return c


def live_key(**over) -> str:
    now = datetime.now(UTC)
    return key(**({"issued_at": now.isoformat(), "not_before": (now - timedelta(days=1)).isoformat(),
                   "expires_at": (now + timedelta(days=365)).isoformat()} | over))


@db
def test_install_through_the_api(office):
    admin, member = client(office, "anna"), client(office, "ben")
    r = admin.get("/api/licence")
    assert r.json()["state"] == "missing" and not r.json()["indexing"]
    assert member.put("/api/admin/licence", json={"text": live_key()}).status_code == 403
    r = admin.put("/api/admin/licence", json={"text": "nonsense"})
    assert r.status_code == 422 and "BEGIN" in r.json()["detail"]
    text = live_key(limits={"users": 1})
    r = admin.put("/api/admin/licence", json={"text": text})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "valid" and body["indexing"] and body["licence"]["licensee"]["name"] == "Muster Architektur AG"
    assert body["usage"] == {"users": 2, "sources": 1} and any("2 von 1" in w for w in body["warnings"])
    assert admin.put("/api/admin/licence", json={"text": text}).status_code == 200  # again: no change
    seen = member.get("/api/licence").json()
    assert seen["state"] == "valid" and "licence" not in seen and "usage" not in seen


@db
def test_install_refuses_expired_and_conflicting(office):
    from dossra.core.db import session_scope
    from dossra.modules import licence as mod

    old = datetime.now(UTC) - timedelta(days=400)
    with session_scope() as s, pytest.raises(LicenceError, match="abgelaufen"):
        mod.install(s, key(issued_at=old.isoformat(), not_before=old.isoformat(),
                           expires_at=(old + timedelta(days=300)).isoformat()), actor_id=None)
    with session_scope() as s:
        mod.install(s, live_key(licence_id="DXL-SAME"), actor_id=None)
    with session_scope() as s, pytest.raises(LicenceError, match="derselben Nummer"):
        mod.install(s, live_key(licence_id="DXL-SAME", licensee={"name": "Andere AG"}), actor_id=None)


@db
def test_edited_row_does_not_count(office):
    from sqlalchemy import update

    from dossra.core.db import session_scope
    from dossra.core.models import Licence
    from dossra.modules import licence as mod

    with session_scope() as s:
        mod.install(s, live_key(), actor_id=None)
    with session_scope() as s:
        s.execute(update(Licence).values(text=key(STRANGER)))
    with session_scope() as s:
        st = mod.status(s)
    assert st.state == "invalid" and not st.indexing


@db
def test_newest_valid_licence_applies(office):
    from dossra.core.db import session_scope
    from dossra.modules import licence as mod

    now = datetime.now(UTC)
    with session_scope() as s:
        mod.install(s, live_key(licence_id="DXL-OLD", issued_at=(now - timedelta(days=2)).isoformat()), actor_id=None)
        mod.install(s, live_key(licence_id="DXL-NEW", not_before=(now + timedelta(days=5)).isoformat()), actor_id=None)
    with session_scope() as s:
        st = mod.status(s)
    assert st.licence.licence_id == "DXL-OLD" and st.indexing  # the newer one only starts in five days


@db
def test_indexing_pauses_without_licence_and_search_keeps_working(office):
    from dossra.core.db import session_scope
    from dossra.core.jobs import JobContext
    from dossra.modules import indexing
    from dossra.modules import licence as mod

    ctx = JobContext(job_id=uuid.uuid4(), kind="", payload={"source_id": str(office["source"])}, attempt=1, actor_id=None)
    assert indexing.sync_all(ctx) == {"skipped": "licence"}
    assert indexing.sync_source(ctx) == {"skipped": "licence"}
    assert indexing.process_pending(ctx) == {"skipped": "licence"}
    admin = client(office, "anna")
    r = admin.post(f"/api/admin/sources/{office['source']}/sync")
    assert r.status_code == 402 and "Suche läuft weiter" in r.json()["detail"]
    assert admin.get("/api/search", params={"q": "Brandschutz"}).status_code == 200

    with session_scope() as s:
        mod.install(s, live_key(), actor_id=None)
    assert indexing.sync_all(ctx) == {"sources": 1}
    assert admin.post(f"/api/admin/sources/{office['source']}/sync").status_code == 200


# --- licence version 2: modules and content (ADR-0001) ----------------------------------------------------------

from dossra.core import module_registry  # noqa: E402
from dossra.core.module_registry import module_states  # noqa: E402


def v2(**over) -> dict:
    return payload(format=licence.FORMAT) | over


def states(lic: LicencePayload | None, now: datetime = NOW, **kw) -> dict[str, module_registry.ModuleStatus]:
    return {m.manifest.id: m for m in module_states(lic, now, **kw)}


def test_v1_key_still_works_and_means_basis_only():
    v = verify(key(), TRUST, allow_dev=False)
    assert v.payload.format == "dossra-licence/1" and v.payload.modules == {}
    assert {m.state for m in states(v.payload).values()} == {"not_licensed"}
    assert evaluate(v.payload, NOW, env="production").indexing  # Basis as before


def test_v1_key_cannot_carry_modules():
    with pytest.raises(ValueError, match="dossra-licence/2"):
        key(modules={"architektur": {}})


def test_v2_roundtrip_with_modules_content_and_download():
    text = licence.encode(v2(modules={"architektur": {}, "ingenieur": {"until": "2027-03-21", "trial": True}},
                             content={"kantone": {"scope": ["SZ", "ZG", "LU", "ZH"]}, "normen": {}},
                             download={"token": "t" * 32}), ISSUER)
    v = verify(text, TRUST, allow_dev=False)
    assert v.payload.modules["ingenieur"].trial and v.payload.content["kantone"].scope == ["SZ", "ZG", "LU", "ZH"]
    assert "token" not in json.dumps(evaluate(v.payload, NOW, env="production").as_dict(full=True))


@pytest.mark.parametrize("bad", [
    {"modules": {"Architektur!": {}}},
    {"modules": {"architektur": {"until": "2099-01-01"}}},  # after the licence ends
    {"content": {"kantone": {"until": "2099-01-01"}}},
    {"modules": {"architektur": {"seats": 3}}},  # unknown field
    {"download": {"token": "short"}},
])
def test_v2_refuses_bad_claims(bad):
    with pytest.raises(ValueError):
        LicencePayload.model_validate(v2(**bad))


def test_module_states_from_the_mock():
    lic = LicencePayload.model_validate(v2(
        modules={"architektur": {}, "ingenieur": {"until": "2027-03-21", "trial": True}},
        content={"kantone": {"scope": ["SZ", "ZG", "LU", "ZH"]}, "normen": {}}))
    st = states(lic)
    assert (st["architektur"].state, st["architektur"].label, st["architektur"].writable) == ("active", "Aktiv", True)
    assert (st["ingenieur"].state, st["ingenieur"].label) == ("trial", "Test, noch 21 Tage")
    assert (st["tech"].state, st["tech"].label, st["tech"].writable) == ("not_licensed", "Nicht lizenziert", False)
    add_ons = {a["id"]: a for a in st["architektur"].as_dict()["add_ons"]}
    assert add_ons["kantone"]["label"] == "Kantone SZ, ZG, LU, ZH" and add_ons["kantone"]["licensed"]
    assert add_ons["normen"]["licensed"] and not add_ons["grundstuecke_plus"]["licensed"]
    assert not st["ingenieur"].as_dict()["add_ons"][0]["licensed"]


def test_projekte_stays_in_basis():
    assert "Projekte" in module_registry.BASIS.includes
    assert all("Projekte" not in m.includes for m in module_registry.MODULES)
    assert [m.id for m in module_registry.MODULES] == ["architektur", "ingenieur", "tech", "treuhand", "immobilien",
                                                       "privat"]


def test_ended_module_gets_grace_then_turns_read_only():
    lic = LicencePayload.model_validate(v2(modules={"architektur": {"until": "2027-02-27"},
                                                    "ingenieur": {"until": "2027-02-27", "trial": True}}))
    st = states(lic)  # NOW is 2027-03-01: two days after the end
    assert st["architektur"].state == "grace" and st["architektur"].writable and st["architektur"].days_left == 29
    assert st["ingenieur"].state == "expired" and not st["ingenieur"].writable  # trials have no grace
    later = states(lic, NOW + timedelta(days=40))
    assert later["architektur"].state == "expired" and later["architektur"].label == "Abgelaufen, nur lesen"
    assert later["architektur"].as_dict()["readable"]  # data stays readable


def test_whole_licence_expiry_ends_modules():
    lic = p(format=licence.FORMAT, modules={"architektur": {}},
            not_before=(NOW - timedelta(days=500)).isoformat(), expires_at=(NOW - timedelta(days=60)).isoformat())
    assert states(lic)["architektur"].state == "expired"


def test_lab_without_key_runs_every_module():
    lab = states(None, everything_on=True)
    assert {m.state for m in lab.values()} == {"active"}
    assert all(a.licensed for m in lab.values() for a in m.add_ons)
    assert {m.state for m in states(None).values()} == {"not_licensed"}


def test_issuing_tool_writes_v2_claims(tmp_path):
    env = {**os.environ, "DOSSRA_LICENCE_PASSPHRASE": "a long test passphrase"}
    run = lambda *a: subprocess.run([sys.executable, str(TOOL), *a], env=env, capture_output=True, text=True,  # noqa: E731
                                    check=True).stdout
    keyfile = tmp_path / "issuer.key"
    out = run("keygen", "--out", str(keyfile), "--dev")
    trust = tmp_path / "trust.json"
    trust.write_text(json.dumps({"keys": [json.loads(out[out.index("{"):])]}))
    lic = tmp_path / "muster.licence"
    run("issue", "--key", str(keyfile), "--licensee", "Muster Architektur AG", "--start", "2027-01-01T00:00:00+00:00",
        "--module", "architektur", "--trial", "ingenieur", "--content", "kantone:SZ,ZG", "--content", "normen",
        "--out", str(lic))
    shown = json.loads(run("inspect", str(lic), "--trust", str(trust)))
    assert shown["format"] == "dossra-licence/2"
    assert shown["modules"] == {"architektur": {"until": None, "trial": False},
                                "ingenieur": {"until": "2027-01-30", "trial": True}}
    assert shown["content"]["kantone"]["scope"] == ["SZ", "ZG"]


@db
def test_modules_api_and_gate(office):
    from dossra.api.licence import require_module
    from dossra.core.db import session_scope
    from dossra.modules import licence as mod

    member = client(office, "ben")
    body = member.get("/api/modules").json()
    assert body["basis"]["name"] == "Dossra Basis" and len(body["modules"]) == 6
    assert {m["state"] for m in body["modules"]} == {"not_licensed"}
    with session_scope() as s:
        assert not mod.module_allowed(s, "architektur")
        with pytest.raises(Exception, match="402") as exc:
            require_module(s, "architektur")
        assert "Daten bleiben lesbar" in exc.value.detail
    with session_scope() as s:
        mod.install(s, live_key(format=licence.FORMAT, modules={"architektur": {}}), actor_id=None)
    with session_scope() as s:
        assert mod.module_allowed(s, "architektur") and not mod.module_allowed(s, "tech")
        assert not mod.module_allowed(s, "unknown")
    got = {m["id"]: m for m in member.get("/api/modules").json()["modules"]}
    assert got["architektur"]["label"] == "Aktiv" and got["tech"]["label"] == "Nicht lizenziert"
    assert member.get("/api/search", params={"q": "Brandschutz"}).status_code == 200


def test_licensed_cantons_follow_scope_and_end():
    def at(**content):
        return module_registry.licensed_cantons(p(format=licence.FORMAT, content=content), NOW)

    assert at() == frozenset()
    assert at(kantone={"scope": ["SZ", "ZG"]}, kantone_weitere={"scope": ["ZH"]}) == {"SZ", "ZG", "ZH"}
    assert at(kantone={}) is None  # a pack without a scope covers every canton
    ended = (NOW - timedelta(days=60)).date().isoformat()
    assert at(kantone={"scope": ["SZ"]}, kantone_weitere={"scope": ["ZH"], "until": ended}) == {"SZ"}
    assert module_registry.licensed_cantons(None, NOW) == frozenset()
    assert module_registry.licensed_cantons(None, NOW, everything_on=True) is None


def test_every_module_switch_exists_in_funktionen():
    from dossra.modules import features

    for m in module_registry.MODULES:
        for x in m.switches:
            assert x.key in {"content": features.CONTENT, "areas": features.AREAS}[x.store], (m.id, x.key)


@db
def test_module_settings_page_and_canton_switches(office):
    from dossra.core.db import session_scope
    from dossra.geodata import is_enabled
    from dossra.modules import licence as mod

    admin = client(office, "anna")
    assert client(office, "ben").get("/api/admin/modules/architektur").status_code == 403
    assert admin.get("/api/admin/modules/nope").status_code == 404
    # Production without a key: nothing licensed, so no switch turns a canton on.
    body = admin.get("/api/admin/modules/architektur").json()
    assert body["module"]["state"] == "not_licensed" and not any(c["licensed"] for c in body["cantons"])

    with session_scope() as s:
        mod.install(s, live_key(format=licence.FORMAT, modules={"architektur": {}},
                                content={"kantone": {"scope": ["SZ", "ZG"]}}), actor_id=None)
    body = admin.get("/api/admin/modules/architektur").json()
    assert [x["key"] for x in body["switches"]] == ["plans", "parcels", "norms"]
    assert len(body["cantons"]) == 26 and {c["code"] for c in body["cantons"] if c["licensed"]} == {"SZ", "ZG"}
    assert "ch.gwr" in {x["key"] for x in body["data"]["parts"]}
    assert admin.get("/api/admin/modules/treuhand").json()["cantons"] is None

    # Off and on again within the licence.
    assert admin.put("/api/admin/daten/zg", json={"enabled": False}).json()["enabled"] is False
    with session_scope() as s:
        assert not is_enabled(s, "zg.grundstuecke") and is_enabled(s, "sz.grundstuecke")
    assert admin.put("/api/admin/daten/zg", json={"enabled": True}).json()["enabled"] is True

    # Outside the licence: refused, and a switch left on from before does not count.
    r = admin.put("/api/admin/daten/zh", json={"enabled": True})
    assert r.status_code == 402 and "Zürich ist nicht lizenziert" in r.json()["detail"]
    assert admin.put("/api/admin/daten/zh", json={"enabled": False}).status_code == 200
    with session_scope() as s:
        assert not is_enabled(s, "zh.grundstuecke") and not is_enabled(s, "zh")
