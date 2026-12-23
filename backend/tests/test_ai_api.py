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


def _concept(body):
    nr = _quote(body["messages"][1]["content"], "Grundlagen:")
    return {"kurz": [{"text": "Das **Konzept**.", "belege": [{"stelle": nr, "zitat": "Demonorm TEST 901 Kapitel 5"}]}]}


def _norm_and_concept(body):
    norm = {"stelle": _quote(body["messages"][1]["content"], "0.7 mm"), "zitat": "Abbrand von 0.7 mm pro Minute"}
    return {"kurz": [*_concept(body)["kurz"], {"text": "Es gelten 0.7 mm pro Minute.", "belege": [norm]}]}


def _ask(env, q=QUESTION, who="mit", **more):
    r = env["as"](who).post("/api/ai/answer", json={"q": q, **more})
    assert r.status_code == 200, r.text
    return r.json()


def test_follow_up_keeps_the_context_and_checks_rights_again(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _switch_on(env)
    env["reply"] = _concept
    chat = _ask(env)["chat_id"]
    r = _ask(env, "Fass das als Tabelle zusammen", chat=chat)
    assert r["found"] and r["sent_talk"] == 1 and "Grundlagen: Demonorm" in r["sent"][0]["text"]  # the cited page first
    assert f"Frage: {QUESTION}\nAntwort: Das Konzept." in _prompt(env)
    r = _ask(env, "Und im alten Entwurf?", chat=chat)
    assert "alten Entwurf" in _prompt(env) and "Grundlagen: Demonorm" in _prompt(env)

    # The file is closed to this person now: neither its text nor the answers made of it go along.
    with session_scope() as s:
        for d in s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf"):
            d.groups = ["leitung"]
    env["reply"] = {"kurz": []}
    r = _ask(env, "Und der Abbrand?", chat=chat)
    assert r["sent_talk"] == 0 and "Demonorm" not in _prompt(env) and "Das Konzept" not in _prompt(env)


def test_answers_are_saved_as_places_and_read_again(env):
    from dossra.core.db import session_scope
    from dossra.core.models import ChatAnswer, Document, DocumentPage

    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    mit = env["as"]("mit")
    assert [(c["id"], c["title"], c["questions"]) for c in mit.get("/api/chats").json()] == [(first["chat_id"], QUESTION, 1)]
    with session_scope() as s:  # the page's text is not copied, only the quote
        stored = json.dumps(s.query(ChatAnswer).one().answer, ensure_ascii=False)
        assert "Demonorm TEST 901 Kapitel 5" in stored and "Tragwerk" not in stored

    def open_chat():
        return mit.get(f"/api/chats/{first['chat_id']}").json()["answers"][0]["answer"]

    a = open_chat()
    assert a["summary"] == first["summary"] and a["sent"] == [] and a["sources"][0]["changed"] is False
    assert {k: a["sources"][0][k] for k in first["sources"][0]} == first["sources"][0]

    def change(**values):
        with session_scope() as s:
            d = s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf").one()
            for k, v in values.items():
                setattr(d, k, v)

    change(groups=["leitung"])
    assert open_chat() is None
    change(groups=["projekte"])  # the rights are back, and so is the answer
    assert open_chat()["found"]
    env["as"]("admin").post("/api/admin/exclusions", json={"kind": "ordner", "pattern": "Projekte/2503"})
    env["as"]("mit")
    assert open_chat() is None
    rule = env["as"]("admin").get("/api/admin/exclusions").json()
    rule = (rule["rules"] if isinstance(rule, dict) else rule)[0]
    env["as"]("admin").delete(f"/api/admin/exclusions/{rule['id']}")
    env["as"]("mit")
    with session_scope() as s:
        d = s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf").one()
        s.get(DocumentPage, (d.id, 1)).text = "Neuer Stand."
    a = open_chat()
    assert a["sources"][0]["changed"] is True and a["sources"][0]["marks"] == []


def test_a_moved_file_is_found_by_its_content_and_member_projects_stay_hidden(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage

    _switch_on(env)
    env["reply"] = _concept
    with session_scope() as s:
        s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf").one().sha256 = "k" * 64
    chat = _ask(env)["chat_id"]

    def move(old, new):
        with session_scope() as s:
            d = s.query(Document).filter(Document.rel_path == old).one()
            text = s.get(DocumentPage, (d.id, 1)).text
            moved = Document(source_id=d.source_id, ref=new, rel_path=new, name="Konzept.pdf", ext="pdf", size=9, mtime=WHEN,
                             groups=d.groups, status="indexed", page_count=1, sha256=d.sha256)
            s.delete(d)
            s.add(moved)
            s.flush()
            s.add(DocumentPage(document_id=moved.id, page_no=1, label="S. 1", text=text))

    move("Projekte/2503/Konzept.pdf", "Projekte/2503/Neu/Konzept.pdf")
    a = env["as"]("mit").get(f"/api/chats/{chat}").json()["answers"][0]["answer"]
    assert a["sources"][0]["path"] == "Projekte/2503/Neu/Konzept.pdf" and a["sources"][0]["project"] == "2503 MFH Obstgarten"
    move("Projekte/2503/Neu/Konzept.pdf", "Projekte/2700/Neu.pdf")  # a project only for its members
    assert env["as"]("mit").get(f"/api/chats/{chat}").json()["answers"][0]["answer"] is None


def test_chats_are_private_and_can_be_changed_and_deleted(env):
    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    url = f"/api/chats/{first['chat_id']}"
    for who in ("chef", "admin"):
        other = env["as"](who)
        assert other.get("/api/chats").json() == [] and other.get(url).status_code == 404
        assert other.patch(url, json={"title": "X"}).status_code == 404 and other.delete(url).status_code == 404
        assert other.delete(f"/api/chats/answers/{first['answer_id']}").status_code == 404
        assert other.post("/api/ai/answer", json={"q": QUESTION, "chat": first["chat_id"]}).status_code == 404
    mit = env["as"]("mit")
    projects = {x["number"]: x["id"] for x in mit.get("/api/projects").json()}
    assert mit.patch(url, json={"title": "Abbrand", "projekt": projects["2503"]}).json()["project"]["number"] == "2503"
    assert mit.patch(url, json={"title": "Holz"}).json()["project"]["number"] == "2503"  # only what was sent changes
    assert len(mit.get("/api/chats", params={"projekt": projects["2503"]}).json()) == 1
    hidden = next(x["id"] for x in env["as"]("admin").get("/api/projects").json() if x["number"] == "2700")
    assert env["as"]("mit").patch(url, json={"projekt": hidden}).status_code == 404
    second = _ask(env, "Und das Konzept?", chat=first["chat_id"])
    assert mit.delete(f"/api/chats/answers/{first['answer_id']}").status_code == 204
    assert [x["id"] for x in mit.get(url).json()["answers"]] == [second["answer_id"]]
    assert mit.delete(url).status_code == 204 and mit.get("/api/chats").json() == []


def test_what_is_saved(env):
    """Halves typed on the search page become one chat; nothing found is kept only inside a chat; an answer asked again
    takes the place of the old one."""
    _switch_on(env)
    env["reply"] = _concept
    _ask(env, "Welcher Abbrand")
    _ask(env, "Welcher Abbrand gilt nach TEST 901")
    first = _ask(env)
    mit = env["as"]("mit")
    assert [c["title"] for c in mit.get("/api/chats").json()] == [QUESTION]
    env["reply"] = {"kurz": []}
    assert _ask(env, "Wer hat das Konzept gemacht?")["chat_id"] is None
    chat = first["chat_id"]
    nothing = _ask(env, "Wer hat das Konzept gemacht?", chat=chat)
    assert nothing["answer_id"]
    env["reply"] = _concept
    again = _ask(env, "Wer hat das Konzept gemacht?", chat=chat, statt=nothing["answer_id"])
    assert again["answer_id"] == nothing["answer_id"]
    assert [x["answer"]["found"] for x in mit.get(f"/api/chats/{chat}").json()["answers"]] == [True, True]
    new = mit.post("/api/chats", json={"title": "Abbrand?"}).json()
    assert new["questions"] == 0 and _ask(env, "Abbrand?", chat=new["id"])["chat_id"] == new["id"]


def _answers(env, who="mit", **params):
    r = env["as"](who).get("/api/answers", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_saved_answer_is_found_by_those_who_may_open_its_sources(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    mine, = _answers(env, q="TEST 901 Abbrand")
    assert mine["question"] == QUESTION and mine["chat_id"] == first["chat_id"]
    others, = _answers(env, "chef", q="Abbrand")
    assert others["chat_id"] is None and others["answer"]["summary"] == first["summary"]
    assert "Mit" not in json.dumps(others) and "m@example.ch" not in json.dumps(others)  # nobody learns who asked
    assert _answers(env, "chef", q="Konzept")  # a word of the answer
    assert _answers(env, "chef", q="Abbrand Schnee") == [] and _answers(env, "chef", q="*") == []
    assert _answers(env, "admin", q="Abbrand") == []  # no NAS groups
    env["as"]("mit").patch(f"/api/chats/{first['chat_id']}", json={"shared": False})
    assert _answers(env, "chef", q="Abbrand") == [] and _answers(env, q="Abbrand")
    env["as"]("mit").patch(f"/api/chats/{first['chat_id']}", json={"shared": True})
    with session_scope() as s:
        s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf").one().groups = ["leitung"]
    assert _answers(env, q="Abbrand") == [] and _answers(env, "chef", q="Abbrand")


def test_saved_answers_of_a_project(env):
    _switch_on(env)
    env["reply"] = _concept
    admin = env["as"]("admin").get("/api/projects").json()
    ids = {x["number"]: x["id"] for x in admin}
    _ask(env, projekt=[ids["2503"]])
    _ask(env, "Was sagt das Konzept zu Abbrand?")
    assert [x["question"] for x in _answers(env, "chef", projekt=ids["2503"])] == [QUESTION]
    assert len(_answers(env, "chef", q="Abbrand")) == 2
    assert env["as"]("chef").get("/api/answers", params={"projekt": ids["2700"]}).status_code == 404


def test_saved_answers_that_cite_a_file_or_a_norm(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document, Norm

    with session_scope() as s:
        docs = {d.rel_path: str(d.id) for d in s.query(Document)}
        norms = {n.code: str(n.id) for n in s.query(Norm)}
        s.get(Document, docs["Projekte/2503/Konzept.pdf"]).sha256 = "k" * 64
        s.get(Document, docs["Archiv/Entwurf.pdf"]).sha256 = "k" * 64  # the same content under another path
    concept, copy, norm_file = (docs[x] for x in ("Projekte/2503/Konzept.pdf", "Archiv/Entwurf.pdf", "Normen/TEST_901.pdf"))

    def asked(who, **params):
        return [x["question"] for x in _answers(env, who, **params)]

    _switch_on(env)
    env["reply"] = _concept
    _ask(env)
    assert asked("chef", datei=concept) == asked("chef", datei=copy) == [QUESTION]
    assert asked("chef", norm=norms["TEST 901"]) == asked("chef", datei=norm_file) == []
    assert "Mit" not in json.dumps(_answers(env, "chef", datei=concept))  # nobody is told who asked

    env["reply"] = _norm_and_concept
    other = _ask(env, "Was gilt nach TEST 901 für den Abbrand?")
    assert asked("chef", norm=norms["TEST 901"]) == asked("chef", datei=norm_file) == ["Was gilt nach TEST 901 für den Abbrand?"]
    assert len(asked("chef", datei=concept)) == 2
    # A link on these pages opens the search with the question: that answer comes first, though the other one is newer.
    assert asked("chef", q=QUESTION)[0] == QUESTION
    assert asked("chef", norm=norms["SR 700"]) == []

    # All sources or nothing: without the right to the concept, the answer is gone from the page of the norm too.
    assert asked("admin", datei=concept) == asked("admin", norm=norms["TEST 901"]) == []
    with session_scope() as s:
        s.get(Document, docs["Projekte/2503/Konzept.pdf"]).groups = ["leitung"]
        s.get(Document, docs["Archiv/Entwurf.pdf"]).groups = ["leitung"]
    assert asked("mit", norm=norms["TEST 901"]) == [] and len(asked("chef", norm=norms["TEST 901"])) == 1
    env["as"]("mit").patch(f"/api/chats/{other['chat_id']}", json={"shared": False})  # "nicht auffindbar"
    assert asked("chef", norm=norms["TEST 901"]) == []


def test_an_answer_replaced_by_a_newer_one_is_not_shown_on_the_old_source(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document, Norm

    with session_scope() as s:
        concept = str(s.query(Document).filter(Document.rel_path == "Projekte/2503/Konzept.pdf").one().id)
        norm = str(s.query(Norm).filter(Norm.code == "TEST 901").one().id)
    _switch_on(env)
    env["reply"] = _norm_and_concept
    _ask(env)
    assert len(_answers(env, "chef", norm=norm)) == 1
    env["reply"] = _concept
    _ask(env, QUESTION.lower(), who="chef")  # asked again by somebody else: the norm is no source any more
    assert _answers(env, "chef", norm=norm) == [] and len(_answers(env, "mit", datei=concept)) == 1


def test_going_on_from_an_answer_of_somebody_else(env):
    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    found, = _answers(env, "chef", q="Abbrand")
    chef = env["as"]("chef")
    chat = chef.post(f"/api/answers/{found['id']}/chat").json()["chat_id"]
    assert chat != first["chat_id"]
    assert [x["question"] for x in chef.get(f"/api/chats/{chat}").json()["answers"]] == [QUESTION]
    assert len(_answers(env, "chef", q="Abbrand")) == 1  # the copy is not a second answer
    assert _ask(env, "Und das Konzept?", who="chef", chat=chat)["sent_talk"] == 1
    mit = env["as"]("mit")
    assert mit.post(f"/api/answers/{found['id']}/chat").json()["chat_id"] == first["chat_id"]
    assert env["as"]("admin").post(f"/api/answers/{found['id']}/chat").status_code == 404
    env["as"]("mit").delete(f"/api/chats/answers/{first['answer_id']}")  # gone for everyone
    assert [x["question"] for x in env["as"]("chef").get(f"/api/chats/{chat}").json()["answers"]] == ["Und das Konzept?"]


def test_the_ai_reads_the_pages_of_saved_answers_but_never_the_answers(env):
    _switch_on(env)
    env["reply"] = lambda body: {"kurz": [{**_concept(body)["kurz"][0], "text": "Merkwort aus der Antwort."}]}
    first = _ask(env)
    assert first["earlier"] == []
    env["reply"] = _concept
    again = _ask(env, who="chef")
    assert len(again["earlier"]) == 1 and "Merkwort" not in _prompt(env)
    assert env["as"]("chef").get(f"/api/chats/{again['chat_id']}").json()["answers"][0]["answer"]["earlier"] == again["earlier"]


def _norm_page(env, who="mit"):
    """The page of TEST 901, as the source of a correction."""
    pages = env["as"](who).get("/api/answers/seiten", params={"q": "TEST 901 Abbrand"}).json()
    assert not any("GEHEIM" in x["text"] for x in pages)  # paid text is not offered
    page = next(x for x in pages if x["kind"] == "norm")
    return {"kind": page["kind"], "id": page["id"], "ref": page["ref"]}


RIGHT = {"text": "Der Abbrand ist **0.7 mm pro Minute**.", "quote": "Abbrand von 0.7 mm pro Minute"}


def test_a_correction_counts_at_once_and_can_be_undone(env):
    from dossra.core.db import session_scope
    from dossra.core.models import AuditEvent

    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    chef, url = env["as"]("chef"), f"/api/answers/{first['answer_id']}"
    copy = chef.post(f"{url}/chat").json()["chat_id"]
    page = _norm_page(env, "chef")
    chef = env["as"]("chef")
    assert chef.post(f"{url}/korrektur", json={**RIGHT, **page}).status_code == 204
    for who in ("mit", "chef"):
        found, = _answers(env, who, q="Abbrand Minute")  # found by its new words
        assert found["answer"]["corrected"] and found["answer"]["summary"][0]["text"] == RIGHT["text"]
        assert [x["title"] for x in found["answer"]["sources"]] == ["TEST 901"]
        assert "Chef" not in json.dumps(found)
    for who, chat in (("mit", first["chat_id"]), ("chef", copy)):
        assert env["as"](who).get(f"/api/chats/{chat}").json()["answers"][0]["answer"]["corrected"]
    now, before = env["as"]("mit").get(f"{url}/verlauf").json()
    assert now["id"] is None and now["corrected"] and not before["corrected"] and before["text"] == "Das **Konzept**."
    with session_scope() as s:
        assert s.query(AuditEvent).filter_by(action="answer.correct", target=first["answer_id"]).count() == 1
    assert env["as"]("mit").post(f"{url}/verlauf/{before['id']}").status_code == 204
    assert not _answers(env, q="Abbrand")[0]["answer"]["corrected"] and _answers(env, q="Abbrand Minute") == []
    assert [x["corrected"] for x in env["as"]("mit").get(f"{url}/verlauf").json()] == [False, True]


def test_a_correction_needs_a_readable_source_that_says_so(env):
    from dossra.core.db import session_scope
    from dossra.core.models import Document

    _switch_on(env)
    env["reply"] = _concept
    url = f"/api/answers/{_ask(env)['answer_id']}/korrektur"
    page = _norm_page(env)
    mit = env["as"]("mit")
    assert "wörtlich" in mit.post(url, json={**RIGHT, **page, "quote": "Abbrand von 0.8 mm"}).json()["detail"]
    r = mit.post(url, json={**RIGHT, **page, "text": "Es sind 0.8 mm."})
    assert r.status_code == 422 and "0.8" in r.json()["detail"]
    with session_scope() as s:
        ids = {d.rel_path: str(d.id) for d in s.query(Document)}
    for path in ("Projekte/2406/Konzept.pdf", "Normen/SIA/Holzbau.pdf", "Projekte/2503/Scan 17.pdf"):  # not theirs, paid, paid
        r = mit.post(url, json={"text": "Falsch.", "quote": "Abbrand", "kind": "file", "id": ids[path], "ref": 1})
        assert r.status_code == 422 and "Quelle" in r.json()["detail"]
    assert env["as"]("admin").post(url, json={**RIGHT, **page}).status_code == 404  # may not open the answer
    assert not _answers(env, q="Abbrand")[0]["answer"]["corrected"]


def test_a_doubtful_answer_is_no_hint_and_a_new_answer_does_not_undo_a_correction(env):
    _switch_on(env)
    env["reply"] = _concept
    first = _ask(env)
    url = f"/api/answers/{first['answer_id']}"
    assert env["as"]("chef").post(f"{url}/fraglich", json={"doubted": True}).status_code == 204
    assert _answers(env, q="Abbrand")[0]["doubted"]
    assert _ask(env, who="chef")["earlier"] == []
    assert not _answers(env, q="Abbrand")[0]["doubted"]  # the new answer goes first
    page = _norm_page(env)
    assert env["as"]("mit").post(f"{url}/korrektur", json={**RIGHT, **page}).status_code == 204
    assert _ask(env)["answer_id"] != first["answer_id"]  # asked again on the search page: a new chat
    found, = _answers(env, q="Abbrand")
    assert found["id"] == first["answer_id"] and found["answer"]["corrected"] and not found["doubted"]
    _ask(env, chat=first["chat_id"], statt=first["answer_id"])  # "Neu beantworten" replaces it, the history keeps it
    assert [x["corrected"] for x in env["as"]("mit").get(f"{url}/verlauf").json()] == [False, True, False]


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
