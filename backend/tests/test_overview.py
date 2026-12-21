"""System › Übersicht ("Was liegt auf meinem NAS?", board "Idee 13") against a real Postgres: totals, space by type,
formats, years, biggest folders, facts, the source filter, and the NAS rule (files a person can't see are not
counted). Needs DOSSRA_TEST_DATABASE_URL (all tables in it are dropped); skipped without it."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from conftest import reset_database

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

NOW = datetime.now(UTC)
OLD = datetime(2015, 6, 1, 12, 0, tzinfo=UTC)
ANCIENT = datetime(1998, 3, 2, 12, 0, tzinfo=UTC)
MB = 1024 * 1024

# rel_path: (size, mtime, groups, status, ext-specific extras)
FILES = {
    "Fotos/2024/IMG_1.jpg": (5 * MB, NOW, ["projekte"], "indexed", {"gps": True}),
    "Fotos/2024/IMG_2.jpg": (5 * MB, NOW, ["projekte"], "indexed", {"sha": "IMG_2"}),
    "Fotos/2024/IMG_2 Kopie.jpg": (5 * MB, OLD, ["projekte"], "indexed", {"sha": "IMG_2"}),
    "Projekte/2401_Muster/Plaene/plan.pdf": (2 * MB, OLD, ["projekte"], "indexed", {"pages": 4, "ocr": True}),
    "Projekte/2401_Muster/bericht.docx": (1 * MB, OLD, ["projekte"], "indexed", {"pages": 3}),
    "Projekte/2401_Muster/modell.ifc": (8 * MB, OLD, ["projekte"], "error", {}),
    "Archiv/scan_1998.tif": (1 * MB, ANCIENT, ["projekte"], "pending", {}),
    "readme.txt": (100, OLD, ["projekte"], "indexed", {"pages": 1}),
    "_Leitung/lohn.xlsx": (50 * MB, NOW, ["leitung"], "indexed", {"pages": 2}),
}


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DOSSRA_DATABASE_URL", URL)
    monkeypatch.setenv("DOSSRA_DATA_DIR", str(tmp_path / "data"))
    from fastapi.testclient import TestClient

    from dossra.api.deps import principal
    from dossra.app import create_app
    from dossra.core.auth import principal_of
    from dossra.core.config import get_settings
    from dossra.core.db import get_engine, reset_engine, session_scope
    from dossra.core.models import Document, DocumentPage, Source, User
    from dossra.core.schema import migrate

    get_settings.cache_clear()
    reset_engine()
    reset_database(get_engine())
    migrate()

    with session_scope() as s:
        people = {"admin": User(email="a@example.ch", name="Admin", role="admin", nas_groups=["projekte"]),
                  "chef": User(email="c@example.ch", name="Chef", role="admin", nas_groups=["projekte", "leitung"]),
                  "mit": User(email="m@example.ch", name="Mit", role="member", nas_groups=["projekte"])}
        s.add_all(people.values())
        nas = Source(name="NAS", provider_id="local.folder", settings={"root_path": "/x"})
        other = Source(name="Archiv-NAS", provider_id="local.folder", settings={"root_path": "/y"})
        s.add_all([nas, other])
        s.flush()
        for rel, (size, mtime, groups, status, extra) in FILES.items():
            name = rel.rsplit("/", 1)[-1]
            d = Document(source_id=nas.id, ref=rel, rel_path=rel, name=name, ext=name.rsplit(".", 1)[-1], size=size,
                         mtime=mtime, groups=groups, status=status, page_count=extra.get("pages", 0),
                         ocr_used=extra.get("ocr", False), sha256=extra.get("sha", rel))
            s.add(d)
            s.flush()
            if extra.get("gps"):
                s.add(DocumentPage(document_id=d.id, page_no=1, label="Foto", text="Kamera: X\nGPS: 47.000000, 8.600000"))
        s.add(Document(source_id=other.id, ref="a.mp4", rel_path="Videos/a.mp4", name="a.mp4", ext="mp4", size=100 * MB,
                       mtime=OLD, groups=["projekte"], status="indexed"))
        ids = {"nas": nas.id, "other": other.id}
        principals = {k: principal_of(v) for k, v in people.items()}

    app = create_app()
    current = {"who": "admin"}
    app.dependency_overrides[principal] = lambda: principals[current["who"]]
    client = TestClient(app)

    def as_(who: str) -> TestClient:
        current["who"] = who
        return client

    ids["as"] = as_
    yield ids
    reset_engine()
    get_settings.cache_clear()


def _kind(data: dict, key: str) -> dict:
    return next(k for k in data["kinds"] if k["key"] == key)


def test_totals_count_only_files_the_nas_groups_allow(env):
    r = env["as"]("admin").get("/api/admin/overview")
    assert r.status_code == 200
    t = r.json()["totals"]
    assert t["files"] == 9  # 8 visible on the NAS + the video on the other source; not lohn.xlsx
    assert t["bytes"] == (5 + 5 + 5 + 2 + 1 + 8 + 1 + 100) * MB + 100
    assert t["sources"] == 2
    assert t["pending"] == 1
    assert t["indexed"] == 8  # indexed and error (an unreadable file is still found by name)
    assert t["share_indexed"] == pytest.approx(8 / 9)
    # Folders with files: Fotos/2024, Projekte/2401_Muster/Plaene, Projekte/2401_Muster, Archiv, the root, Videos.
    assert t["folders"] == 6
    assert t["recent_bytes"] == 10 * MB and t["recent_kind"] == "Fotos"

    chef = env["as"]("chef").get("/api/admin/overview").json()["totals"]
    assert chef["files"] == 10 and chef["recent_bytes"] == 60 * MB


def test_space_by_type_formats_and_years(env):
    d = env["as"]("admin").get("/api/admin/overview").json()
    assert _kind(d, "fotos") | {"ext": None} == {"key": "fotos", "label": "Fotos", "ext": None, "files": 4,
                                                 "bytes": 16 * MB}
    assert _kind(d, "dokumente")["files"] == 3  # pdf, docx, txt
    assert _kind(d, "plaene")["bytes"] == 8 * MB
    assert _kind(d, "videos")["bytes"] == 100 * MB
    assert _kind(d, "andere")["files"] == 0
    assert [f["ext"] for f in d["formats"]][:3] == ["mp4", "jpg", "ifc"]
    years = {y["year"]: y for y in d["years"]}
    assert len(years) == 15 and max(years) == NOW.year
    assert years[NOW.year]["bytes"] == 10 * MB
    assert years[2015]["files"] == 6  # three office files, the readme, the photo copy, the video
    first = d["years"][0]
    assert first["older"] is True and first["files"] >= 1  # the 1998 scan counts in the first bar


def test_facts(env):
    d = env["as"]("admin").get("/api/admin/overview").json()
    f = d["facts"]
    assert f["oldest"]["name"] == "scan_1998.tif"
    assert (f["photos"], f["photos_located"]) == (4, 1)
    assert (f["pages"], f["ocr_pages"]) == (8, 4)
    assert f["unreadable"] == 1
    assert f["duplicate_bytes"] == 5 * MB  # IMG_2 and its copy have the same hash
    assert f["unchanged_files"] == 7  # everything but the two new photos
    assert [x["name"] for x in d["sources"]] == ["Archiv-NAS", "NAS"]


def test_source_filter(env):
    d = env["as"]("admin").get(f"/api/admin/overview?quelle={env['nas']}").json()
    assert d["totals"]["files"] == 8 and d["totals"]["sources"] == 1
    assert len(d["sources"]) == 2  # the menu still lists every source


def test_members_get_no_overview(env):
    assert env["as"]("mit").get("/api/admin/overview").status_code == 403


def test_tree_starts_with_the_sources_then_folders_and_biggest_files(env):
    c = env["as"]("admin")
    top = c.get("/api/admin/overview/tree").json()
    assert [(f["name"], f["bytes"]) for f in top["folders"]] == [("Archiv-NAS", 100 * MB), ("NAS", 27 * MB + 100)]
    nas = str(env["nas"])
    root = c.get(f"/api/admin/overview/tree?quelle={nas}").json()
    assert [(f["name"], f["files"]) for f in root["folders"]] == [("Fotos", 3), ("Projekte", 3), ("Archiv", 1)]
    assert root["folders"][0]["path"] == "Fotos"
    assert [f["name"] for f in root["files_list"]] == ["readme.txt"]  # files right at the root
    assert root["files"] == 8 and root["more_files"] == 0
    sub = c.get(f"/api/admin/overview/tree?quelle={nas}&pfad=Projekte/2401_Muster").json()
    assert [f["path"] for f in sub["folders"]] == ["Projekte/2401_Muster/Plaene"]
    assert [f["name"] for f in sub["files_list"]] == ["modell.ifc", "bericht.docx"]


def test_tree_hides_files_the_nas_groups_do_not_allow(env):
    nas = str(env["nas"])

    def names(who: str) -> list[str]:
        return [f["name"] for f in env["as"](who).get(f"/api/admin/overview/tree?quelle={nas}").json()["folders"]]

    assert "_Leitung" not in names("admin")
    assert names("chef")[0] == "_Leitung"
