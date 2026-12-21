"""Privat mode (Idee 18): Steuerordner, QR bills, deadlines, photos, clean-up and Mein Zuhause.

The parsing tests need nothing. The API tests need Postgres (DOSSRA_TEST_DATABASE_URL, see test_saved_searches.py)
and are skipped without it.
"""

from __future__ import annotations

import io
import os
import zipfile
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import reset_database

from dossra.modules import home, zuhause


def swiss_today() -> date:
    """The app's "today". The test machine runs in UTC, where it is still yesterday just after midnight in Zurich."""
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


TEST_DB = os.environ.get("DOSSRA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not TEST_DB, reason="DOSSRA_TEST_DATABASE_URL not set")

QR_BILL = """Rechnung Strom Oktober bis Dezember
Zahlbar bis 31.12.2026
Empfangsschein
Konto / Zahlbar an
CH44 3199 9123 0008 8901 2
Elektrizitätswerk Musterdorf
Zahlteil
Währung Betrag
CHF 184.50
"""


# --- parsing --------------------------------------------------------------------------------------------------------

def test_parse_qr_bill():
    b = home.parse_qr_bill(QR_BILL)
    assert b.creditor == "Elektrizitätswerk Musterdorf"
    assert b.amount == 184.50
    assert b.currency == "CHF"
    assert b.due == date(2026, 12, 31)


def test_parse_qr_bill_without_due_date():
    b = home.parse_qr_bill("Zahlteil\nKonto / Zahlbar an\nCH12 0000 0000 0000 0000 0\nGemeinde Muster\n"
                           "Währung Betrag\nCHF 1'096.00\n")
    assert (b.creditor, b.amount, b.due) == ("Gemeinde Muster", 1096.0, None)


def test_amount_prefers_total_line():
    assert home.amount_in("Position CHF 12.00\nTotal Einzahlung 2026 CHF 7'258.00\nZins 3.10 CHF") == 7258.0
    assert home.amount_in("Betrag 120.00 CHF") == 120.0
    assert home.amount_in("keine Zahl") is None


def test_chf_swiss_format():
    assert home.chf(7258) == "7'258"
    assert home.chf(184.5) == "184.50"
    assert home.chf(1234567.05) == "1'234'567.05"


def test_tax_year_switches_in_october():
    assert home.tax_year(date(2026, 12, 21)) == 2026
    assert home.tax_year(date(2027, 3, 1)) == 2026
    assert home.tax_year(date(2027, 10, 1)) == 2027


def test_until_matches_the_mock():
    today = date(2026, 12, 21)
    assert home.until(date(2027, 2, 28), today) == "in 69 T."
    assert home.until(date(2027, 4, 14), today) == "in 4 Mt."
    assert home.until(date(2027, 6, 2), today) == "in 5 Mt."
    assert home.until(date(2027, 9, 30), today) == "2027"
    assert home.until(today, today) == "heute"
    assert home.until(date(2026, 12, 1), today) == "abgelaufen"


def test_next_per_kind_keeps_the_mock_order():
    from dossra.core.models import Deadline

    xs = [Deadline(kind=k, title=t, due=d) for k, t, d in [
        ("vertrag", "Handyabo", date(2027, 2, 28)), ("ausweis", "Pass", date(2027, 4, 14)),
        ("vertrag", "Internet", date(2027, 5, 1)), ("garantie", "Waschmaschine", date(2027, 6, 2)),
        ("versicherung", "Hausrat", date(2027, 9, 30))]]
    assert [x.title for x in home.next_per_kind(xs)] == ["Pass", "Handyabo", "Hausrat", "Waschmaschine"]


def test_zuhause_readers():
    assert zuhause.solar([{"attributes": {"klasse": 3}}, {"attributes": {"klasse": 4}}]) == "sehr gut"
    assert zuhause.solar([]) is None
    assert zuhause.radon([{"attributes": {"radonprob": 5}}]) == "geringes Risiko"
    assert zuhause.radon([{"attributes": {"radonprob": 30}}]) == "erhöhtes Risiko"
    assert zuhause.noise([{"attributes": {"lr_tag": 51.6}}]) == "52 dB Tag"
    assert zuhause.hazard([]) == "keine"


def test_home_facts_with_fake_geo_admin():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("SearchServer"):
            return httpx.Response(200, json={"results": [{"attrs": {"label": "<b>Musterweg 1</b> 6440 Brunnen",
                                                                    "y": 2688000.0, "x": 1205000.0}}]})
        layers = request.url.params["layers"]
        assert "ch.bag.radonkarte" in layers
        return httpx.Response(200, json={"results": [
            {"layerBodId": "ch.bfe.solarenergie-eignung-daecher", "attributes": {"klasse": 4}},
            {"layerBodId": "ch.bag.radonkarte", "attributes": {"radonprob": 4}},
            {"layerBodId": "ch.bafu.laerm-strassenlaerm_tag", "attributes": {"lr_tag": 52}}]})

    zuhause.clear_cache()
    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = zuhause.home_facts("Musterweg 1, Brunnen", client=client, now=1000.0)
    assert out["address"] == "Musterweg 1 6440 Brunnen"
    assert [(f["label"], f["value"]) for f in out["facts"]] == [
        ("Solarpotenzial Dach", "sehr gut"), ("Radon", "geringes Risiko"), ("Naturgefahren", "keine"),
        ("Strassenlärm", "52 dB Tag")]
    # Kept for a day: the second call asks nobody.
    zuhause.home_facts("Musterweg 1, Brunnen", client=client, now=2000.0)
    assert len(calls) == 2
    zuhause.clear_cache()


# --- API ------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["DOSSRA_DATABASE_URL"] = TEST_DB or ""
    os.environ["DOSSRA_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    os.environ["DOSSRA_EMBEDDED_WORKERS"] = "0"
    os.environ["DOSSRA_EMBEDDED_SCHEDULER"] = "false"
    os.environ["DOSSRA_MODE"] = "privat"
    os.environ["DOSSRA_HOME_CANTON"] = "SZ"
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine
    from dossra.search.index import reset_index

    get_settings.cache_clear()
    reset_engine()
    reset_index()
    reset_database(get_engine())
    from dossra.core.schema import migrate

    migrate()
    yield tmp_path_factory
    os.environ.pop("DOSSRA_MODE")
    os.environ.pop("DOSSRA_HOME_CANTON")
    get_settings.cache_clear()
    reset_index()


@pytest.fixture(scope="module")
def family(env):
    """Two parents (group 'familie') and a teenager (group 'kinder'). The tax papers are in 'familie' only."""
    from dossra.core import auth
    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentPage, Source, User
    from dossra.modules.indexing import push_documents

    root = env.mktemp("nas")
    now = datetime.now(UTC)
    taken = (now.date().replace(year=now.year - 3)).strftime("%d.%m.%Y")
    files = [
        # (path, groups, text, mtime)
        ("Steuern/2026/Lohnausweis 2026.pdf", ["familie"], "Lohnausweis 2026 Muster AG Bruttolohn", now),
        ("Steuern/2026/Säule 3a 2026.pdf", ["familie"],
         "Bescheinigung Säule 3a gebundene Vorsorge 2026\nTotal Einzahlungen 2026 CHF 7'258.00", now),
        ("Steuern/2026/Spende Rotes Kreuz.pdf", ["familie"], "Spendenbestätigung 2026\nSpende CHF 200.00", now),
        ("Steuern/2026/Spende Tierheim.pdf", ["familie"], "Spendenbestätigung 2026\nBetrag CHF 280.00", now),
        ("Steuern/2025/Lohnausweis 2025.pdf", ["familie"], "Lohnausweis 2025 Muster AG", now),
        ("Rechnungen/Strom.pdf", ["familie"], QR_BILL, now),
        ("Rechnungen/Wasser.pdf", ["familie"], QR_BILL.replace("Elektrizitätswerk Musterdorf", "Gemeinde Wasser")
         .replace("31.12.2026", "15.12.2026").replace("184.50", "96.00"), now),
        ("Fotos/2023-12 Ferien Engadin/IMG_0001.jpg", ["familie", "kinder"], f"Aufgenommen: {taken} 10:00", now),
        ("Fotos/2023-12 Ferien Engadin/IMG_0002.jpg", ["familie", "kinder"], f"Aufgenommen: {taken} 11:00", now),
        ("Bilder/Bildschirmfoto 2024-01-02.png", ["familie"], "", now - timedelta(days=500)),
        ("Backups/Laptop-2021/Dokumente/a.docx", ["familie"], "", now - timedelta(days=900)),
        ("Backups/Laptop-2021/Dokumente/b.docx", ["familie"], "", now - timedelta(days=800)),
        ("Steuern/2026/Lohnausweis Kopie.pdf", ["familie"], "Lohnausweis 2026 Muster AG Bruttolohn", now),
    ]
    with session_scope() as s:
        parent = User(email="lea@example.ch", name="Lea Muster", nas_groups=["familie"])
        teen = User(email="tim@example.ch", name="Tim Muster", nas_groups=["kinder"])
        s.add_all([parent, teen])
        src = Source(name="Familien-NAS", provider_id="local.folder", settings={"root_path": str(root)},
                     default_groups=["familie"])
        s.add(src)
        s.flush()
        ids = {}
        for path, groups, text, mtime in files:
            f = root / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(text.encode() or b"x" * 1000)
            d = Document(source_id=src.id, ref=path, rel_path=path, name=path.rsplit("/", 1)[-1],
                         ext=path.rsplit(".", 1)[-1], mtime=mtime, size=len(text) or 1000, status="indexed",
                         groups=groups, sha256="same" if "Lohnausweis" in path and "2026" in path else None)
            s.add(d)
            s.flush()
            if text:
                s.add(DocumentPage(document_id=d.id, page_no=1, label="1", text=text))
            ids[path] = d.id
        s.flush()
        push_documents(s, list(ids.values()))
        tokens = {"lea": auth.create_session(s, parent), "tim": auth.create_session(s, teen)}
    return {"tokens": tokens, "ids": ids}


def client(family, who: str):
    from fastapi.testclient import TestClient

    from dossra.app import create_app

    c = TestClient(create_app())
    c.cookies.set("dossra_session", family["tokens"][who])
    return c


@needs_db
def test_start_tax_folder(family):
    r = client(family, "lea").get("/api/home/start")
    assert r.status_code == 200, r.text
    tax = r.json()["tax"]
    assert tax["year"] == home.tax_year(swiss_today())
    items = {i["label"]: i for i in tax["items"]}
    if tax["year"] != 2026:
        pytest.skip("demo files are for tax year 2026")
    assert items["Lohnausweis"]["status"] == "gefunden"
    assert items["Säule 3a Bescheinigung"]["detail"] == "Bank · 7'258 CHF"
    assert items["Spenden"]["detail"] == "2 Belege · 480 CHF"
    assert items["Krankenkasse Prämien"]["status"] == "fehlt"
    assert tax["note"] == "Säule 3a: Höchstbetrag 2026 laut ESTV erreicht."
    assert tax["deadline"] == "31.03.2027"
    assert [x["label"] for x in tax["links"]] == ["DBG Art. 33", "Wegleitung SZ 2026"]
    # The 2025 Lohnausweis is not in the 2026 folder.
    assert all("2025" not in f["path"] for f in items["Lohnausweis"]["files"])


@needs_db
def test_tax_folder_respects_nas_groups(family):
    tax = client(family, "tim").get("/api/home/steuern").json()
    assert all(i["found"] == 0 for i in tax["items"])
    start = client(family, "tim").get("/api/home/start").json()
    assert start["bills"] == []
    assert start["cleanup"]["backups"]["count"] == 0


@needs_db
def test_expected_count_makes_a_line_partial(family):
    c = client(family, "lea")
    item = next(i for i in c.get("/api/home/steuern").json()["items"] if i["label"] == "Säule 3a Bescheinigung")
    r = c.put(f"/api/home/steuern/items/{item['id']}", json={"label": item["label"], "detail": "Bank",
                                                            "query": item["query"], "expected": 2})
    assert r.status_code == 200
    again = next(i for i in r.json()["items"] if i["id"] == item["id"])
    assert again["status"] == "teilweise"
    c.put(f"/api/home/steuern/items/{item['id']}", json={"label": item["label"], "detail": "Bank",
                                                        "query": item["query"], "expected": 1})


@needs_db
def test_tax_zip_has_only_found_files(family):
    r = client(family, "lea").get("/api/home/steuern/zip")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "LIESMICH.txt" in names
    if home.tax_year(swiss_today()) == 2026:
        assert any(n.endswith("Säule 3a 2026.pdf") for n in names)
    assert not any("2025" in n for n in names)


@needs_db
def test_bills_open_then_paid(family):
    c = client(family, "lea")
    bills = c.get("/api/home/rechnungen").json()
    assert [b["creditor"] for b in bills] == ["Gemeinde Wasser", "Elektrizitätswerk Musterdorf"]
    assert bills[0]["amount"] == 96.0 and bills[0]["due"] == "2026-12-15" and bills[0]["paid"] is None
    assert c.put(f"/api/home/rechnungen/{bills[0]['id']}", json={"paid": True}).status_code == 200
    bills = c.get("/api/home/rechnungen").json()
    assert [b["creditor"] for b in bills] == ["Elektrizitätswerk Musterdorf", "Gemeinde Wasser"]
    assert bills[1]["paid"] is not None
    # Someone who may not see the bill cannot mark it.
    assert client(family, "tim").put(f"/api/home/rechnungen/{bills[0]['id']}", json={"paid": True}).status_code == 404


@needs_db
def test_deadlines_crud(family):
    c = client(family, "lea")
    due = swiss_today() + timedelta(days=69)
    r = c.post("/api/home/fristen", json={"kind": "vertrag", "title": "Handyabo", "due": due.isoformat()})
    assert r.status_code == 200, r.text
    x = r.json()
    assert x["until"] == "in 69 T." and x["detail"] == f"kündbar bis {due.strftime('%d.%m.%Y')}"
    assert c.post("/api/home/fristen", json={"kind": "kaffee", "title": "x", "due": due.isoformat()}).status_code == 422
    assert [f["title"] for f in c.get("/api/home/start").json()["deadlines"]] == ["Handyabo"]
    assert c.delete(f"/api/home/fristen/{x['id']}").status_code == 200
    assert c.get("/api/home/fristen").json() == []


@needs_db
def test_photos_on_this_day(family):
    photos = client(family, "tim").get("/api/home/start").json()["photos"]
    assert photos["years"] == 3 and photos["label"] == "Ferien Engadin" and photos["count"] == 2
    assert len(photos["photos"]) == 2


@needs_db
def test_cleanup(family):
    cl = client(family, "lea").get("/api/home/start").json()["cleanup"]
    assert cl["screenshots"]["count"] == 1
    assert cl["backups"]["largest"]["name"] == "Laptop-2021"
    assert cl["duplicates"]["groups"] == 1


@needs_db
def test_zuhause_without_address(family):
    r = client(family, "lea").get("/api/home/zuhause").json()
    assert r["facts"] == [] and "DOSSRA_HOME_ADDRESS" in r["note"]


@needs_db
def test_office_mode_has_no_home_api(family):
    from dossra.core.config import get_settings

    os.environ["DOSSRA_MODE"] = "buero"
    get_settings.cache_clear()
    try:
        assert client(family, "lea").get("/api/home/start").status_code == 404
        assert client(family, "lea").get("/api/auth/me").json()["mode"] == "buero"
    finally:
        os.environ["DOSSRA_MODE"] = "privat"
        get_settings.cache_clear()
