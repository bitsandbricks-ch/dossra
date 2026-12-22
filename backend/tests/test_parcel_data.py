"""The building-data modules on a parcel's page: the job per parcel, the stored feeds, switches and failures.
No network: the site checks are replaced. Needs ``DOSSRA_TEST_DATABASE_URL`` (all tables are dropped)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select
from test_grundstuecke_api import env, pytestmark  # noqa: F401  (env is a fixture; skips without a database)

from dossra.core.db import session_scope
from dossra.core.models import DataItem, DataSetting, Job, Parcel, ParcelCheck
from dossra.geodata import service, sites
from dossra.geodata.fetchers import Entry, FetchError
from dossra.modules import parcel_data


def _parcel_id(c, q: str) -> str:
    return c.get("/api/grundstuecke", params={"q": q}).json()["items"][0]["id"]


def _part(body: dict, key: str) -> dict:
    return next(p for x in body["sections"] for p in x["parts"] if p["key"] == key)


def _run_jobs() -> int:
    """Run the waiting parcel jobs as the worker would."""
    with session_scope() as s:
        waiting = [(j.id, j.payload) for j in s.scalars(select(Job).where(Job.kind == "parcel.checks",
                                                                          Job.status == "queued"))]
        for j in s.scalars(select(Job).where(Job.id.in_([i for i, _ in waiting]))):
            j.status = "succeeded"
    for _, payload in waiting:
        parcel_data.check_job(SimpleNamespace(payload=payload), pause=lambda _s: None)
    return len(waiting)


def test_first_open_asks_once_and_keeps_the_answer(env, monkeypatch):  # noqa: F811
    places = []

    def check(client, place, pause):
        places.append(place)
        return [Entry(external_id="x", title="ISOS: Schwyz", kind="Ortsbild (ISOS)", url="https://example.ch/isos")]

    monkeypatch.setitem(sites.CHECKS, "ch.inventare", check)
    c = env["as"]("lead")
    pid = _parcel_id(c, "Schwyz 4410")
    body = c.get(f"/api/grundstuecke/{pid}/daten").json()
    assert body["running"] is True and _part(body, "ch.inventare")["status"] == "laeuft"
    c.get(f"/api/grundstuecke/{pid}/daten")  # polling does not queue a second job
    assert _run_jobs() == 1
    body = c.get(f"/api/grundstuecke/{pid}/daten").json()
    part = _part(body, "ch.inventare")
    assert body["running"] is False and part["status"] == "da" and part["items"][0]["title"] == "ISOS: Schwyz"
    assert "ein Punkt auf dem Grundstück" in part["note"]
    assert (places[0].e, places[0].n, places[0].canton) == (2687000.0, 1220000.0, "SZ")
    assert _run_jobs() == 0  # fresh: not asked again
    assert c.post(f"/api/grundstuecke/{pid}/daten").json()["running"] is True  # "Jetzt aktualisieren"


def test_source_not_read_in_the_canton_is_not_called_nothing_found(env, monkeypatch):  # noqa: F811
    c = env["as"]("lead")
    pid = UUID(_parcel_id(c, "Schwyz 4410"))
    soil = [{"title": "Baugrundklasse C"}]
    with session_scope() as s:
        s.get(Parcel, pid).canton = "UR"
        s.add(ParcelCheck(parcel_id=pid, part_key="ch.gefahren", items=[]))
        s.add(ParcelCheck(parcel_id=pid, part_key="ch.nutzungsplanung", items=[]))
    body = c.get(f"/api/grundstuecke/{pid}/daten").json()
    assert _part(body, "ch.gefahren")["status"] == "kanton_aus"
    assert _part(body, "ch.baugesuche")["status"] == "kanton_aus"  # Uri is not on the Amtsblattportal
    assert _part(body, "ch.nutzungsplanung")["status"] == "da"  # read, nothing found
    with session_scope() as s:
        s.get(ParcelCheck, (pid, "ch.gefahren")).items = soil
    part = _part(c.get(f"/api/grundstuecke/{pid}/daten").json(), "ch.gefahren")
    assert part["status"] == "da" and part["items"] == soil
    assert part["note"].startswith("Die Gefahrenkarte des Kantons UR liest Dossra nicht.")


def test_failed_source_keeps_the_last_answer_and_is_tried_again(env, monkeypatch):  # noqa: F811
    def down(client, place, pause):
        raise FetchError("api3.geo.admin.ch nicht erreichbar.")

    monkeypatch.setitem(sites.CHECKS, "ch.inventare", down)
    c = env["as"]("lead")
    pid = _parcel_id(c, "Schwyz 4410")
    with session_scope() as s:
        s.add(ParcelCheck(parcel_id=pid, part_key="ch.inventare", items=[{"title": "alt"}],
                          fetched_at=datetime.now(UTC) - timedelta(days=40)))
    c.get(f"/api/grundstuecke/{pid}/daten")
    assert _run_jobs() == 1
    part = _part(c.get(f"/api/grundstuecke/{pid}/daten").json(), "ch.inventare")
    assert part["status"] == "fehler" and "nicht erreichbar" in part["error"] and part["items"] == [{"title": "alt"}]
    assert _run_jobs() == 0  # not at once
    with session_scope() as s:
        s.get(ParcelCheck, (pid, "ch.inventare")).fetched_at = datetime.now(UTC) - timedelta(hours=2)
    c.get(f"/api/grundstuecke/{pid}/daten")
    assert _run_jobs() == 1


def test_switched_off_is_not_asked_and_its_answers_are_deleted(env):  # noqa: F811
    c = env["as"]("lead")
    pid = _parcel_id(c, "Schwyz 4410")
    with session_scope() as s:
        s.add(ParcelCheck(parcel_id=pid, part_key="ch.inventare", items=[{"title": "x"}]))
        s.flush()
        service.set_enabled(s, "ch.inventare", False, None)
    assert _part(c.get(f"/api/grundstuecke/{pid}/daten").json(), "ch.inventare")["status"] == "aus"
    with session_scope() as s:
        assert s.scalars(select(ParcelCheck).where(ParcelCheck.part_key == "ch.inventare")).all() == []
        payloads = s.scalars(select(Job.payload).where(Job.kind == "parcel.checks"))
        assert all("ch.inventare" not in x["parts"] for x in payloads)


def test_tenders_of_the_canton(env):  # noqa: F811
    c = env["as"]("lead")
    sz, zg = _parcel_id(c, "Schwyz 4410"), _parcel_id(c, "Oberägeri 1234")
    first = _part(c.get(f"/api/grundstuecke/{sz}/daten").json(), "ch.ausschreibungen")
    assert first["status"] == "laeuft"  # never read before: the feed job is started
    with session_scope() as s:
        assert s.scalar(select(Job).where(Job.kind == "daten.fetch", Job.dedupe_key == "ch.ausschreibungen"))
        s.add(DataSetting(key="ch.ausschreibungen", enabled=True, last_run_at=datetime.now(UTC), last_ok=True))
        s.add(DataSetting(key="zg", enabled=False))
        for i, kt in enumerate(["SZ"] * 12 + ["ZG"]):
            s.add(DataItem(part_key="ch.ausschreibungen", external_id=str(i), title=f"Los {i}", canton=kt,
                           published=date(2026, 12, 1) + timedelta(days=i)))
    part = _part(c.get(f"/api/grundstuecke/{sz}/daten").json(), "ch.ausschreibungen")
    assert part["total"] == 12 and len(part["items"]) == 10 and part["items"][0]["title"] == "Los 11"
    assert part["scope"] == "Kanton SZ"
    # The module Zug is switched off, so its tenders are not read: say so instead of "nothing found".
    assert _part(c.get(f"/api/grundstuecke/{zg}/daten").json(), "ch.ausschreibungen")["status"] == "kanton_aus"


def test_building_applications_of_the_municipality_own_address_first(env):  # noqa: F811
    c = env["as"]("lead")
    pid = _parcel_id(c, "Schwyz 4410")
    with session_scope() as s:
        x = s.get(Parcel, pid)
        x.bfs_nr = 1372
        for ext, title, bfs, day in [("a", "Baugesuch - Muster, Bahnhofstrasse 5, Schwyz", "1372", 1),
                                     ("b", "Baugesuch - Muster, Asetstrasse, Schwyz", "1372", 9),
                                     ("c", "Baugesuch - Muster, Seeweg, Freienbach", "1322", 9)]:
            s.add(DataItem(part_key="ch.baugesuche", external_id=ext, title=title, canton="SZ",
                           published=date(2026, 12, day), data={"municipalityId": bfs}))
        s.flush()
        found = parcel_data._feed(s, "ch.baugesuche", x)
    assert [i["title"].split(", ")[1] for i in found["items"]] == ["Bahnhofstrasse 5", "Asetstrasse"]
    assert found["scope"] == "Gemeinde Schwyz"


def test_a_cantons_own_checks_are_only_for_its_parcels():
    from dossra.core.models import Parcel
    from dossra.modules import parcel_data

    schwyz, zug = Parcel(canton="SZ"), Parcel(canton="ZG")
    assert parcel_data._covers("sz.denkmal", schwyz) and not parcel_data._covers("sz.denkmal", zug)
    assert parcel_data._covers("ch.inventare", zug)
    assert "sz.denkmal" in parcel_data.SECTIONS["inventare"] and "sz.umwelt" in parcel_data.SECTIONS["gefahren"]
