"""Exports from the canton, per parcel: what each reader keeps, and what is refused (other parcel, owner data)."""

from __future__ import annotations

import json
import sqlite3
import struct

import pytest

from dossra.core.models import Parcel
from dossra.modules import parcel_imports as pi

X = Parcel(egrid="CH900000000004", canton="SZ", municipality="Ingenbohl", number="3120", e=2688000.0, n=1206000.0)


def square(e, n, r=50):
    return [[e - r, n - r], [e + r, n - r], [e + r, n + r], [e - r, n + r], [e - r, n - r]]


def geojson(*features):
    return json.dumps({"type": "FeatureCollection", "name": "Zonenplan", "features": [
        {"type": "Feature", "properties": p, "geometry": g} for p, g in features]}).encode()


def area(*rings):
    return {"type": "Polygon", "coordinates": list(rings)}


def pdf(text: str) -> bytes:
    content = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode("latin-1")
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(content), content),
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (i, o)
    start = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start


def test_geojson_keeps_only_what_lies_on_the_parcel():
    out = pi.read("zonen.geojson", geojson(({"zone": "W3"}, area(square(X.e, X.n))),
                                           ({"zone": "K"}, area(square(X.e + 500, X.n)))), X)
    assert [f["values"] for f in out["features"]] == [{"zone": "W3"}]
    assert out["facts"] == [{"label": "Objekte in der Datei", "value": "2"}]


def test_a_hole_in_an_area_is_not_part_of_it():
    with pytest.raises(ValueError, match="nichts auf dieser Parzelle"):
        pi.read("z.geojson", geojson(({"zone": "W3"}, area(square(X.e, X.n), square(X.e, X.n, 10)))), X)


def test_points_and_lines_count_when_near():
    near = {"type": "Point", "coordinates": [X.e + 20, X.n]}
    line = {"type": "LineString", "coordinates": [[X.e - 500, X.n + 10], [X.e + 500, X.n + 10]]}
    far = {"type": "Point", "coordinates": [X.e + 40, X.n]}
    out = pi.read("p.geojson", geojson(({"n": "near"}, near), ({"n": "line"}, line), ({"n": "far"}, far)), X)
    assert [f["values"]["n"] for f in out["features"]] == ["near", "line"]


def test_owner_fields_refuse_the_file_also_far_away():
    for name in ("Eigentümer", "EIGENTUEMER_NAME", "owner"):
        with pytest.raises(ValueError, match="Eigentümerdaten"):
            pi.read("p.geojson", geojson(({"a": 1}, area(square(X.e, X.n))),
                                         ({name: "Muster"}, area(square(X.e + 900, X.n)))), X)


def test_pdf_must_name_this_parcel_and_no_owner():
    out = pi.read("auszug.pdf", pdf("Kataster der belasteten Standorte, E-GRID CH 9000 0000 0004"), X)
    assert out["egrid_found"] is True
    assert pi.read("brief.pdf", pdf("Auskunft des Amtes ohne Nummer"), X)["egrid_found"] is False
    with pytest.raises(ValueError, match="gehört zu CH900000000009"):
        pi.read("auszug.pdf", pdf("Auszug zu E-GRID CH900000000009"), X)
    with pytest.raises(ValueError, match="Eigentümerdaten"):
        pi.read("scan.pdf", pdf("Auszug aus dem Grundbuch, CH900000000004"), X)
    with pytest.raises(ValueError, match="Eigentümerdaten"):
        pi.read("Grundbuchauszug 3120.pdf", b"", X)
    with pytest.raises(ValueError, match="Scan"):
        pi.read("scan.pdf", pdf(""), X)


def test_oereb_json():
    def doc(egrid):
        return json.dumps({"GetExtractByIdResponse": {"extract": {
            "CreationDate": "2026-12-01T08:00:00", "RealEstate": {"EGRID": egrid, "LandRegistryArea": 1870}}}}).encode()

    out = pi.read("oereb.json", doc(X.egrid), X)
    assert out["facts"] == [{"label": "Stand", "value": "2026-12-01"}, {"label": "Fläche", "value": "1870 m²"}]
    with pytest.raises(ValueError, match="gehört zu"):
        pi.read("oereb.json", doc("CH900000000009"), X)


def test_geopackage(tmp_path):
    ring = square(X.e, X.n)
    wkb = struct.pack("<BIII", 1, 3, 1, len(ring)) + b"".join(struct.pack("<2d", *p) for p in ring)
    path = tmp_path / "x.gpkg"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT)")
    db.execute("INSERT INTO gpkg_geometry_columns VALUES ('schutz', 'geom')")
    db.execute("CREATE TABLE schutz (fid INTEGER, objekt TEXT, geom BLOB)")
    db.execute("INSERT INTO schutz VALUES (1, 'Kapelle', ?)", (b"GP\x00\x01" + struct.pack("<i", 2056) + wkb,))
    db.commit()
    db.close()
    out = pi.read("denkmal.gpkg", path.read_bytes(), X)
    assert out["features"] == [{"layer": "schutz", "values": {"fid": "1", "objekt": "Kapelle"}}]


def test_unknown_or_broken_files():
    for name, data, message in [("plan.dwg", b"x", "Format"), ("a.json", b"{", "nicht lesbar"),
                                ("a.json", b"{}", "Weder GeoJSON"), ("a.gpkg", b"x" * 200, "nicht lesbar"),
                                ("a.pdf", b"x", "nicht lesbar")]:
        with pytest.raises(ValueError, match=message):
            pi.read(name, data, X)
