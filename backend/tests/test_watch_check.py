"""The weekly change check (norms.check_watches) against a real Postgres, with Fedlex, EUR-Lex and the VKF feed
answered by a fake transport. Needs DOSSRA_TEST_DATABASE_URL (see test_norms_api.py)."""

from __future__ import annotations

import uuid
from urllib.parse import parse_qs

import httpx
import pytest
import test_norms_api as norms_api

pytestmark = norms_api.pytestmark
env = norms_api.env

ENTRIES = [
    {"code": "SR 700", "edition": "1979", "title": "Raumplanungsgesetz (RPG)", "publisher": "Fedlex",
     "full_text_url": "https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/de"},
    {"code": "EU 305/2011", "edition": "2011", "title": "Bauproduktenverordnung", "publisher": "EU",
     "full_text_url": "https://eur-lex.europa.eu/eli/reg/2011/305/oj"},
    {"code": "VKF-BSR 16-15", "edition": "2015", "title": "Flucht- und Rettungswege", "publisher": "VKF",
     "full_text_url": "https://www.bsvonline.ch/de/brandschutzvorschriften"},
    {"code": "SIA 265", "edition": "2021", "title": "Holzbau", "publisher": "SIA"},
]

FEED = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>{title}</title><link>https://www.bsvonline.ch/de/aktuell/x</link><pubDate>{date}</pubDate></item>
</channel></rss>"""


class FakeSources:
    """Answers like the real sources; change the attributes to publish a new version."""

    def __init__(self):
        self.fedlex = "2026-07-01"
        self.eurlex = "02011R0305-20260529"
        self.feed = ("Fragen zu den VKF-Brandschutzvorschriften 2015", "Tue, 24 Nov 2026 00:00:00 Z")
        self.hosts: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.hosts.append(req.url.host)
        if req.url.host == "fedlex.data.admin.ch":
            assert "cc/1979/1573_1573_1573" in parse_qs(req.content.decode())["query"][0]
            return httpx.Response(200, json={"results": {"bindings": [
                {"act": {"value": "https://fedlex.data.admin.ch/eli/cc/1979/1573_1573_1573"},
                 "latest": {"value": self.fedlex}}]}})
        if req.url.host == "publications.europa.eu":
            return httpx.Response(200, json={"results": {"bindings": [
                {"celex": {"value": "32011R0305"}, "latest": {"value": self.eurlex}}]}})
        if req.url.host == "www.bsvonline.ch":
            return httpx.Response(200, text=FEED.format(title=self.feed[0], date=self.feed[1]))
        return httpx.Response(404)


@pytest.fixture
def check(env, monkeypatch):
    from dossra.core.config import get_settings
    from dossra.core.jobs import JobContext
    from dossra.modules import norms as nm

    monkeypatch.setenv("DOSSRA_OUTBOUND_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(nm, "PAGE_PAUSE_SECONDS", 0)
    fake = FakeSources()
    real_client = httpx.Client
    monkeypatch.setattr(nm.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(fake), **kw))
    for e in ENTRIES:
        assert env("admin").post("/api/norms", json=e).status_code == 201

    def run() -> dict:
        return nm.check_watches(JobContext(job_id=uuid.uuid4(), kind="norms.check_watches", payload={}, attempt=1,
                                           actor_id=None))

    run.fake = fake
    run.real_client = real_client
    return run


def test_free_entries_are_watched_and_a_new_version_raises_one_alert(env, check):
    first = check()
    assert first == {"added": 3, "checked": 3, "changed": 0, "failed": 0}  # SR 700, EU 305/2011, VKF feed; not SIA
    watches = {w["name"]: w for w in env("admin").get("/api/watches").json()}
    assert set(watches) == {"SR 700 Raumplanungsgesetz (RPG)", "EU 305/2011 Bauproduktenverordnung",
                            "VKF Brandschutzvorschriften: Aktuell"}
    rpg = watches["SR 700 Raumplanungsgesetz (RPG)"]
    assert (rpg["source"], rpg["auto"], rpg["version"]) == ("fedlex", True, "2026-07-01")
    assert rpg["status"] == "ok, Fassung gültig ab 01.07.2026"
    assert watches["VKF Brandschutzvorschriften: Aktuell"]["version"] == "2026-11-24"
    assert env("admin").get("/api/alerts").json() == []  # the first check only sets the baseline

    assert check()["changed"] == 0  # nothing new: no alert
    check.fake.fedlex = "2027-01-01"
    check.fake.feed = ("Verzeichnisse überarbeitet", "Mon, 14 Dec 2026 00:00:00 Z")
    assert check() == {"added": 0, "checked": 3, "changed": 2, "failed": 0}
    alerts = {a["title"]: a for a in env("admin").get("/api/alerts").json()}
    rpg_alert = alerts["Neue Fassung: SR 700 Raumplanungsgesetz (RPG) (Fassung gültig ab 01.01.2027)"]
    assert rpg_alert["kind"] == "watch_changed" and rpg_alert["norm_id"] is not None
    assert "https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/20270101/de" in rpg_alert["body"]
    assert "(bisher Fassung gültig ab 01.07.2026)" in rpg_alert["body"]
    assert "Neu bei VKF Brandschutzvorschriften: Aktuell: Verzeichnisse überarbeitet" in alerts
    assert check()["changed"] == 0  # the same version never alerts twice


def test_paused_watch_stays_off_and_paid_standards_are_never_asked(env, check):
    check()
    rpg = next(w for w in env("admin").get("/api/watches").json() if w["source"] == "fedlex")
    assert env("admin").patch(f"/api/watches/{rpg['id']}", json={"enabled": False}).status_code == 200
    check.fake.hosts.clear()
    out = check()
    assert out["added"] == 0 and out["checked"] == 2  # the paused watch is neither re-added nor checked
    assert "fedlex.data.admin.ch" not in check.fake.hosts
    assert all("sia" not in h for h in check.fake.hosts)


def test_source_down_marks_the_watch_and_keeps_its_version(env, check, monkeypatch):
    check()
    from dossra.modules import norms as nm

    def broken(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if req.url.host == "fedlex.data.admin.ch" else check.fake(req)

    monkeypatch.setattr(nm.httpx, "Client", lambda **kw: check.real_client(transport=httpx.MockTransport(broken), **kw))
    out = check()
    assert out["failed"] == 1 and out["changed"] == 0
    rpg = next(w for w in env("admin").get("/api/watches").json() if w["source"] == "fedlex")
    assert rpg["status"] == "Fehler: HTTPStatusError" and rpg["version"] == "2026-07-01"


def test_manual_watch_gets_its_source_from_the_link(env):
    admin = env("admin")
    r = admin.post("/api/watches", json={"name": "DSG", "url": "https://www.fedlex.admin.ch/eli/cc/2022/491/de"})
    assert r.status_code == 201
    w = next(w for w in admin.get("/api/watches").json() if w["id"] == r.json()["id"])
    assert (w["source"], w["auto"]) == ("fedlex", False)
    admin.patch(f"/api/watches/{w['id']}", json={"url": "https://www.sz.ch/baugesetz"})
    w = next(w for w in admin.get("/api/watches").json() if w["id"] == r.json()["id"])
    assert w["source"] == "seite"
