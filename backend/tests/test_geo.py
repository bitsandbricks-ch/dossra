"""Grundstück lookup against a fake geo.admin.ch and ÖREB service (tests/geo_fake.py): no network, no database."""

from __future__ import annotations

import geo_fake
import pytest

from dossra.geo import geoadmin, oereb
from dossra.modules import site


def test_text_reads_every_shape():
    assert oereb.text("x") == "x"
    assert oereb.text([{"Language": "fr", "Text": "f"}, {"Language": "de", "Text": "d"}]) == "d"
    assert oereb.text({"LocalisedText": [{"Language": "it", "Text": "i"}]}) == "i"
    assert oereb.text(None) == ""


@pytest.mark.parametrize(("type_code", "legend", "want"), [
    ("W3", "Wohnzone 3", "W3"),
    ("1110", "Wohnzone 3 (W3)", "W3"),
    ("1110", "Wohnzone 3", None),
    ("WG2a", "", "WG2a"),
    ("", "Kernzone (K)", "K"),
])
def test_zone_code(type_code, legend, want):
    assert oereb.zone_code(type_code, legend) == want


def _land_use(*rows: tuple[str, str, int | None]) -> dict:
    """An extract as Schwyz sends it: no sub-theme, only the federal type code (seen live 2026-12-22)."""
    return {"GetExtractByIdResponse": {"extract": {"RealEstate": {"RestrictionOnLandownership": [
        {"Theme": {"Code": "ch.Nutzungsplanung"}, "TypeCode": code, "AreaShare": area,
         "LegendText": [{"Language": "de", "Text": legend}]} for code, legend, area in rows]}}}}


def test_zone_is_the_base_use_not_an_overlay():
    hazard = ("53.9.1", "Perimeter Abgrenzung Gefahrenkarte", 422)
    s = oereb.summarize(_land_use(hazard, ("52.5.1", "Gewässerraumzone (überlagert)", 67),
                                  ("12.1.1", "Gewerbezone", 48), ("11.4.1", "Wohnzone 4 Geschosse a", 422)))
    assert s["zone_label"] == "Wohnzone 4 Geschosse a" and s["zone"] is None
    assert oereb.summarize(_land_use(hazard))["zone_label"] is None  # only overlays: no zone rather than a wrong one


def test_summarize_extract():
    s = oereb.summarize(geo_fake.EXTRACT)
    assert s["egrid"] == geo_fake.EGRID and s["area"] == 1240 and s["number"] == "1234"
    assert s["zone"] == "W3" and s["zone_label"] == "Wohnzone 3 (W3)" and s["es"] == "II"
    assert s["documents"] == [{"title": "Bauordnung der Gemeinde", "url": "https://example.org/bauordnung.pdf"}]
    affected = [t["name"] for t in s["themes"] if t["affected"]]
    assert affected == ["Nutzungsplanung (kantonal/kommunal)", "Lärmempfindlichkeitsstufen"]
    assert [t["name"] for t in s["themes"] if not t["affected"]][0] == "Gewässerraum"


def test_lookup_by_address_fills_every_section():
    with geo_fake.client() as c:
        r = site.lookup(c, "Lindenweg 4, Oberägeri ZG")
    d = r["data"]
    assert d["parcel"]["egrid"] == geo_fake.EGRID and d["parcel"]["number"] == "1234"
    assert d["parcel"]["canton"] == "ZG" and d["parcel"]["area"] == 1240 and len(d["parcel"]["polygon"]) == 5
    assert d["zone"]["code"] == "W3" and d["zone"]["source"] == "ÖREB-Kataster"
    assert d["oereb"]["es"] == "II" and d["oereb"]["service"] == geo_fake.OEREB_BASE
    assert len(d["buildings"]) == 1  # the same EGID twice in the layer counts once
    b = d["buildings"][0]
    assert (b["egid"], b["year"], b["flats"], b["heating"]) == ("190123456", 1962, 6, "Öl")
    assert d["height"] == 742.3
    assert d["solar"] == {"class": 4, "label": "sehr gut", "mwh": 21.0}  # class 1 roof left out
    assert d["ground_class"] == "C"
    assert d["notes"] == []
    assert set(r["maps"]) == {"zonen", "luftbild", "laerm", "gefahren"}
    assert d["map"]["layers"] == ["zonen", "luftbild", "laerm", "gefahren"]


def test_lookup_by_egrid():
    with geo_fake.client() as c:
        d = site.lookup(c, "egrid:" + geo_fake.EGRID, with_maps=False)["data"]
    assert d["parcel"]["egrid"] == geo_fake.EGRID
    assert abs(d["location"]["e"] - geo_fake.E) < 5


def test_missing_sources_say_not_found():
    missing = {"ch.bafu.gefahren-baugrundklassen", "ch.bfe.solarenergie-eignung-daecher"}
    with geo_fake.client(missing=missing) as c:
        d = site.lookup(c, "Lindenweg 4, Oberägeri", with_maps=False)["data"]
    assert d["ground_class"] is None and d["solar"] is None
    assert d["zone"]["code"] == "W3"  # the rest is still there


def test_oereb_down_keeps_the_rest():
    with geo_fake.client(down={"oereb.example-kanton.ch", "wms.geo.admin.ch"}) as c:
        r = site.lookup(c, "Lindenweg 4, Oberägeri")
    d = r["data"]
    assert d["oereb"] is None
    assert d["zone"]["code"] is None and d["zone"]["label"] == "Wohnzonen"  # Bauzonen Schweiz as fallback
    assert d["parcel"]["egrid"] == geo_fake.EGRID
    assert any(n.startswith("ÖREB-Auszug") for n in d["notes"]) and r["maps"] == {}


def test_unknown_address():
    with geo_fake.client() as c, pytest.raises(LookupError):
        site.lookup(c, "Nirgendwo 1")


def test_geo_admin_down_raises_geo_error():
    with geo_fake.client(down={"api3.geo.admin.ch"}) as c, pytest.raises(geoadmin.GeoError):
        site.lookup(c, "Lindenweg 4, Oberägeri")


def test_only_address_and_coordinates_leave_the_office():
    calls: list[str] = []
    with geo_fake.client(calls=calls) as c:
        site.lookup(c, "Lindenweg 4, Oberägeri")
    hosts = {u.split("/")[2] for u in calls}
    assert hosts == {"api3.geo.admin.ch", "wms.geo.admin.ch", "oereb.example-kanton.ch"}


def test_pdf_must_be_a_pdf():
    with geo_fake.client() as c:
        assert oereb.extract_pdf(c, geo_fake.OEREB_BASE, geo_fake.EGRID).startswith(b"%PDF")
        with pytest.raises(geoadmin.GeoError):
            oereb.extract_pdf(c, "https://oereb.example-kanton.ch/nix", geo_fake.EGRID)


def test_lookup_skips_sources_that_are_switched_off():
    off = {"zg.grundstuecke", "ch.gwr", "ch.sonne", "ch.gefahren", "ch.karten"}
    with geo_fake.client() as c:
        r = site.lookup(c, "Lindenweg 4, Oberägeri ZG", enabled=lambda key: key not in off)
    d = r["data"]
    assert d["oereb"] is None and d["buildings"] == [] and d["solar"] is None and d["ground_class"] is None
    assert d["parcel"]["egrid"] == geo_fake.EGRID  # the federal base data is still there
    assert "ÖREB-Kataster: Kanton ZG ist ausgeschaltet oder nicht lizenziert" in d["notes"]
    assert set(r["maps"]) == {"zonen"}
