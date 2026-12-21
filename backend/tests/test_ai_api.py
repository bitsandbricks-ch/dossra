"""KI-Antworten against a real Postgres, with a fake AI service: settings and key, NAS rights, what never reaches the
AI, and the checked answer. Needs DOSSRA_TEST_DATABASE_URL (all tables in it are dropped); skipped without it."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import httpx
import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

WHEN = datetime(2025, 3, 15, 10, 0, tzinfo=UTC)
CONCEPT = "Grundlagen: Demonorm TEST 901 Kapitel 5 für Abbrand. Tragwerk nach SIA 265."
FILES = {  # path -> (text, NAS group)
    "Projekte/2503/Konzept.pdf": (CONCEPT, "projekte"),
    "Projekte/2406/Konzept.pdf": (CONCEPT.replace("Grundlagen", "Basis"), "leitung"),
    "Projekte/2700/Konzept.pdf": ("Abbrand im Projekt nur für Mitglieder.", "projekte"),
    "Archiv/Entwurf.pdf": ("Abbrand im alten Entwurf.", "projekte"),
    "Normen/TEST_901.pdf": ("Es gilt ein Abbrand von 0.7 mm pro Minute.", "projekte"),
    "Normen/SIA/Holzbau.pdf": ("GEHEIM-A Abbrand nach Norm.", "projekte"),
    "Projekte/2503/Kopie.pdf": ("GEHEIM-B Abbrand. SIA 265, Copyright © 2021 by SIA Zurich", "projekte"),
    "Projekte/2503/Scan 17.pdf": ("GEHEIM-C Abbrand.", "projekte"),
    "Projekte/2503/Scan 18.pdf": ("GEHEIM-C Abbrand.", "projekte"),
    "Projekte/2503/VKF BSR 16-15.pdf": ("GEHEIM-D Abbrand.", "projekte"),
}
QUESTION = "Welcher Abbrand gilt nach TEST 901?"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core import crypto
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Document, DocumentPage, Norm, NormPage, Project, ProjectFolder, Source, User
    from dossra.core.schema import migrate
    from dossra.modules import ai_answers, ai_provider
    from dossra.modules.indexing import push_documents, reindex_norms

    get_settings.cache_clear()
    crypto._key.cache_clear()
    ai_answers._ASKED.clear()
    reset_engine()
    reset_database(get_engine())
    migrate()
    with session_scope() as s:
        people = {"admin": User(email="a@example.ch", name="Admin", role="admin", nas_groups=[]),
                  "mit": User(email="m@example.ch", name="Mit", role="member", nas_groups=["projekte"]),
                  "chef": User(email="c@example.ch", name="Chef", role="member", nas_groups=["projekte", "leitung"])}
        s.add_all(people.values())
        src = Source(name="NAS", provider_id="local.folder", settings={"root_path": str(tmp_path)})
        s.add(src)
        s.flush()
        for number, name, who in (("2503", "MFH Obstgarten", "buero"), ("2700", "Geheimprojekt", "mitglieder")):
            pr = Project(number=number, name=name, visibility=who)
            s.add(pr)
            s.flush()
            s.add(ProjectFolder(project_id=pr.id, source_id=src.id, path_prefix=f"Projekte/{number}"))
        docs = {}
        for rel, (text, group) in FILES.items():
            d = Document(source_id=src.id, ref=rel, rel_path=rel, name=rel.rsplit("/", 1)[1], ext="pdf", size=9, mtime=WHEN,
                         groups=[group], status="indexed", page_count=1, sha256="c" * 64 if "Scan" in rel else None)
            s.add(d)
            s.flush()
            s.add(DocumentPage(document_id=d.id, page_no=1, label="S. 1", text=text))
            docs[rel] = d
        s.flush()

        def norm(code, edition, publisher, text, doc=None, **more):
            n = Norm(code=code, edition=edition, title="Holzbau", publisher=publisher, text_indexed=text is not None,
                     text_status="geladen" if text else None, **more)
            s.add(n)
            s.flush()
            if text:
                s.add(NormPage(norm_id=n.id, page_no=1, label="S. 5", text=text, document_id=doc.id if doc else None))

        norm("TEST 901", "2026", "Demo", FILES["Normen/TEST_901.pdf"][0], docs["Normen/TEST_901.pdf"],
             file_path="Normen/TEST_901.pdf")
        # A paid standard with its text from "Scan 17": neither that file nor its copy "Scan 18" may be sent.
        norm("SIA 265", "2021", "SIA", "GEHEIM-C Abbrand.", docs["Projekte/2503/Scan 17.pdf"],
             file_path="Projekte/2503/Scan 17.pdf", viewer_url="https://example.org/viewer")
        norm("VKF-BSR 16-15", "2015", "VKF", "GEHEIM-E Abbrand der VKF.", full_text_url="https://example.org/vkf.pdf")
        norm("MuKEn", "2014", "EnDK", "GEHEIM-F Abbrand, Lizenz ungeprüft.", full_text_url="https://example.org/m.pdf")
        norm("SR 700", "1979", "Fedlex", "Das Gesetz kennt keinen Abbrand.", pack="recht_ch",
             full_text_url="https://example.org/sr")
        s.flush()
        push_documents(s, [d.id for d in docs.values()])
        principals = {k: principal_of(v) for k, v in people.items()}
    reindex_norms()

    out = {"sent": [], "reply": {"kurz": [], "nicht_gefunden": []}, "status": 200}

    def service(request: httpx.Request) -> httpx.Response:
        out["sent"].append(request)
        if out["status"] != 200:
            return httpx.Response(out["status"], json={})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "modell-b"}, {"id": "modell-a"}]})
        reply = out["reply"](json.loads(request.content)) if callable(out["reply"]) else out["reply"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    monkeypatch.setattr(ai_provider, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(service)))
    app = create_app()
    current = {"who": "admin"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    out["as"] = as_
    yield out
    reset_engine()
    crypto._key.cache_clear()
    get_settings.cache_clear()


def _switch_on(env, **more):
    r = env["as"]("admin").put("/api/admin/ai", json={"enabled": True, "product_id": "4711", "api_key": "geheimer-key", **more})
    assert r.status_code == 200, r.text
    return r.json()


def _prompt(env) -> str:
    return json.loads(env["sent"][-1].content)["messages"][1]["content"]


def _quote(prompt: str, quote: str) -> int:
    """The number of the passage that holds this quote."""
    return next(i for i, part in enumerate(prompt.split("<stelle ")[1:], start=1) if quote in part)


def test_settings_are_for_admins_and_never_return_the_key(env):
    assert env["as"]("mit").get("/api/admin/ai").status_code == 403
    assert env["as"]("mit").put("/api/admin/ai", json={"enabled": True}).status_code == 403
    admin = env["as"]("admin")
    st = admin.get("/api/admin/ai").json()
    assert st["enabled"] is False and st["provider"] == "infomaniak"
    assert st["reads"] == {"files": True, "laws": True, "vkf": False}
    r = admin.put("/api/admin/ai", json={"enabled": True})
    assert r.status_code == 422 and "API-Schlüssel" in r.json()["detail"]
    r = admin.put("/api/admin/ai", json={"enabled": True, "api_key": "geheimer-key"})
    assert r.status_code == 422 and "Produktnummer" in r.json()["detail"]
    assert admin.get("/api/admin/ai").json()["has_key"]["infomaniak"] is False  # refused as a whole
    assert admin.put("/api/admin/ai", json={"product_id": "1/../2"}).status_code == 422
    assert admin.put("/api/admin/ai", json={"reads": {"paid": True}}).status_code == 422  # no switch for paid standards

    st = _switch_on(env)
    assert st["enabled"] and [k for k, on in st["has_key"].items() if on] == ["infomaniak"]
    assert "geheimer-key" not in json.dumps(st)
    from dossra.core.db import session_scope
    from dossra.core.models import AppSetting, AuditEvent

    with session_scope() as s:
        assert "geheimer-key" not in json.dumps(s.get(AppSetting, "ai").value)
        assert all("geheimer-key" not in json.dumps(e.detail) for e in s.query(AuditEvent))
    # A provider without a key, or the key removed: off again.
    assert admin.put("/api/admin/ai", json={"provider": "proton"}).json()["enabled"] is False
    st = _switch_on(env, provider="infomaniak")
    assert st["enabled"] and admin.put("/api/admin/ai", json={"api_key": ""}).json()["enabled"] is False


def test_connection_check(env):
    admin = env["as"]("admin")
    assert admin.post("/api/admin/ai/test").json()["ok"] is False and env["sent"] == []
    _switch_on(env)
    r = admin.post("/api/admin/ai/test").json()
    assert r["ok"] and r["models"] == ["modell-a", "modell-b"]
    call = env["sent"][-1]
    assert str(call.url) == "https://api.infomaniak.com/2/ai/4711/openai/v1/chat/completions"
    assert call.headers["authorization"] == "Bearer geheimer-key"
    env["status"] = 401
    r = admin.post("/api/admin/ai/test").json()
    assert r["ok"] is False and "API-Schlüssel" in r["detail"]


def test_off_means_nothing_is_sent(env, monkeypatch):
    mit = env["as"]("mit")
    assert mit.get("/api/search", params={"q": QUESTION}).json()["ai"] is False
    assert mit.post("/api/ai/answer", json={"q": QUESTION}).status_code == 409
    _switch_on(env)
    assert env["as"]("mit").get("/api/search", params={"q": QUESTION}).json()["ai"] is True
    env["as"]("admin").put("/api/admin/features", json={"areas": {"questions": False}})
    assert env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).status_code == 409
    env["as"]("admin").put("/api/admin/features", json={"areas": {"questions": True}})
    from dossra.core.config import get_settings

    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "false")
    get_settings.cache_clear()
    assert env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).status_code == 409
    assert env["sent"] == []


def test_answer_with_sources(env):
    _switch_on(env)

    def reply(body):
        prompt = body["messages"][1]["content"]
        return {"kurz": [
            {"text": "TEST 901 rechnet mit **0.7 mm** pro Minute.",
             "belege": [{"stelle": _quote(prompt, "0.7 mm"), "zitat": "Abbrand von 0.7 mm pro Minute"}]},
            {"text": "Das Konzept MFH Obstgarten stützt sich darauf.",
             "belege": [{"stelle": _quote(prompt, "Grundlagen:"), "zitat": "Demonorm TEST 901 Kapitel 5 für Abbrand"}]},
            {"text": "Früher waren es 0.65 mm.", "belege": [{"stelle": 1, "zitat": "Früher waren es 0.65 mm"}]},
        ], "nicht_gefunden": ["Welche Ausgabe das Konzept meint."]}

    env["reply"] = reply
    r = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).json()
    assert r["found"] and len(r["summary"]) == 2 and r["dropped"] == 1 and r["words"] == ["Abbrand", "TEST 901"]
    norm, file = r["sources"]
    assert norm["label"] == "TEST 901:2026 · S. 5" and norm["status"] == "gültig"
    assert norm["document_id"] and norm["page_no"] == 1  # opens the office's file on the right page
    assert file["label"] == "Konzept.pdf, 15.03.2025 · S. 1" and file["project"] == "2503 MFH Obstgarten"
    a, b = file["marks"][0]
    assert file["text"][a:b] == "Demonorm TEST 901 Kapitel 5 für Abbrand"
    assert [(n["code"], n["edition"], n["viewer_url"]) for n in r["unread"]] == [("SIA 265", "2021", "https://example.org/viewer")]
    assert r["not_found"] == ["Welche Ausgabe das Konzept meint."] and r["provider"] == "Infomaniak"
    assert len(r["sent"]) == _prompt(env).count("<stelle ")

    from dossra.core.db import session_scope
    from dossra.core.models import AuditEvent

    with session_scope() as s:
        event = s.query(AuditEvent).filter_by(action="ai.ask").one()
        assert event.detail == {"provider": "infomaniak", "passages": str(len(r["sent"]))}  # not the question


def test_only_what_the_person_may_open_is_sent(env):
    _switch_on(env)
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    assert "Grundlagen: Demonorm" in _prompt(env) and "Basis: Demonorm" not in _prompt(env)
    assert "nur für Mitglieder" not in _prompt(env)
    env["as"]("chef").post("/api/ai/answer", json={"q": QUESTION})
    assert "Basis: Demonorm" in _prompt(env)
    # The admin has no NAS groups: no files, and no norm text that comes from a file.
    env["as"]("admin").post("/api/ai/answer", json={"q": QUESTION})
    assert "Demonorm" not in _prompt(env) and "0.7 mm" not in _prompt(env) and "Das Gesetz" in _prompt(env)


def test_the_database_decides_when_rights_changed_after_indexing(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _switch_on(env)
    with session_scope() as s:
        for d in s.query(Document):
            d.groups = ["leitung"]
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    assert "Demonorm" not in _prompt(env) and "0.7 mm" not in _prompt(env)


def test_paid_standards_never_reach_the_ai_and_vkf_only_when_allowed(env):
    _switch_on(env)
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    assert "GEHEIM" not in _prompt(env)
    env["as"]("admin").put("/api/admin/ai", json={"reads": {"vkf": True}})
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    prompt = _prompt(env)
    assert "GEHEIM-D" in prompt and "GEHEIM-E" in prompt
    assert not any(f"GEHEIM-{x}" in prompt for x in "ABCF")


def test_read_switches_exclusions_and_filters(env):
    _switch_on(env)
    admin = env["as"]("admin")
    admin.post("/api/admin/exclusions", json={"kind": "ordner", "pattern": "Archiv"})
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    assert "alten Entwurf" not in _prompt(env)
    env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION, "normen": "aus", "jahr": "2025"})
    assert "Das Gesetz" not in _prompt(env) and "Grundlagen: Demonorm" in _prompt(env)
    n = len(env["sent"])
    r = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION, "normen": "aus", "jahr": "1999"}).json()
    assert r["found"] is False and r["sent"] == [] and len(env["sent"]) == n  # nothing to read: nobody is asked
    env["as"]("admin").put("/api/admin/ai", json={"reads": {"files": False, "laws": False}})
    r = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).json()
    assert r["sent"] == [] and len(env["sent"]) == n


def test_nothing_found(env):
    _switch_on(env)
    env["reply"] = {"kurz": [], "nicht_gefunden": ["Ein Wert"]}
    r = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).json()
    assert r["found"] is False and r["summary"] == [] and r["sections"] == [] and r["sources"] == []


def test_follow_up_keeps_the_context_and_checks_rights_again(env):
    _switch_on(env)

    def reply(body):
        nr = _quote(body["messages"][1]["content"], "Grundlagen:")
        return {"kurz": [{"text": "Das Konzept.", "belege": [{"stelle": nr, "zitat": "Demonorm TEST 901 Kapitel 5"}]}]}

    env["reply"] = reply
    first = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION}).json()
    talk = {"verlauf": [{"frage": QUESTION, "antwort": "Das Konzept."}],
            "belege": [{"id": x["id"], "ref": x["ref"]} for x in first["sources"]]}
    r = env["as"]("mit").post("/api/ai/answer", json={"q": "Fass das als Tabelle zusammen", **talk}).json()
    assert r["found"] and r["sent_talk"] == 1 and "Grundlagen: Demonorm" in r["sent"][0]["text"]  # the cited page first
    assert f"Frage: {QUESTION}\nAntwort: Das Konzept." in _prompt(env)
    r = env["as"]("mit").post("/api/ai/answer", json={"q": "Und im alten Entwurf?", **talk}).json()
    assert "alten Entwurf" in _prompt(env) and "Grundlagen: Demonorm" in _prompt(env)

    # Naming a page does not open it: another person's sources, a member-only project, a paid standard.
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    with session_scope() as s:
        talk["belege"] = [{"id": str(d.id), "ref": 1} for d in s.query(Document)]
    env["reply"] = {"kurz": []}
    env["as"]("mit").post("/api/ai/answer", json={"q": "Und weiter?", **talk})
    assert not any(x in _prompt(env) for x in ("Basis: Demonorm", "nur für Mitglieder", "GEHEIM"))


def test_service_errors_are_german(env):
    _switch_on(env)
    env["status"] = 429
    r = env["as"]("mit").post("/api/ai/answer", json={"q": QUESTION})
    assert r.status_code == 502 and "zu viele Anfragen" in r.json()["detail"]


def test_a_question_is_searched_by_its_words(env):
    mit = env["as"]("mit")
    r = mit.get("/api/search", params={"q": QUESTION}).json()
    assert r["question"] and r["question_words"] == ["Abbrand", "TEST 901"] and r["documents"] >= 1
    # No file has every word: any of them counts.
    r = mit.get("/api/search", params={"q": "Welcher Abbrand gilt für Unauffindbares?"}).json()
    assert r["documents"] > 1
    r = mit.get("/api/search", params={"q": "Abbrand"}).json()
    assert r["question"] is False and r["question_words"] == []
