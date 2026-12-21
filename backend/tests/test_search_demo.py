"""Search quality over the demo share (demo-data/). Indexes the share the way the server does (extract without
OCR, folder rules from seed.json) and checks that words in the files are found, and that permissions hold.

Uses demo-data/out/ if it exists, else generates the share into a temp folder (about 20 seconds). Skipped when the
generator is not in the repository.
"""

import json
import re
import subprocess
import sys
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dossra.core.access import groups_for
from dossra.extract import SUPPORTED, extract
from dossra.search.index import IndexDoc, SearchIndex, fold
from dossra.search.service import Searcher

DEMO = Path(__file__).resolve().parents[2] / "demo-data"
EVERY_GROUP = ["projekte", "buero-leitung", "administration", "lernende", "extern-partner"]


class _Rule:
    def __init__(self, path_prefix: str, groups: list[str]) -> None:
        self.path_prefix, self.groups = path_prefix, groups


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = DEMO / "out"
    if not (out / "manifest.json").exists():
        if not (DEMO / "generate.py").exists():
            pytest.skip("demo-data/generate.py not in this checkout")
        out = tmp_path_factory.mktemp("demo")
        subprocess.run([sys.executable, str(DEMO / "generate.py"), "--out", str(out)], check=True, capture_output=True)
    share = next(p for p in out.iterdir() if p.is_dir())  # the share folder, e.g. Dossra-Demo
    seed = json.loads((out / "seed.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())["files"]
    rules = [_Rule(r["path"], r["groups"]) for r in seed["access_rules"]]

    index = SearchIndex(tmp_path_factory.mktemp("index"))
    batch: dict[str, list[IndexDoc]] = {}
    texts: dict[str, str] = {}
    for f in sorted(share.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(share).as_posix()
        ext = f.suffix.lower().lstrip(".")
        pages = []
        if ext in SUPPORTED:
            try:
                pages = extract(f.read_bytes(), ext, ocr=False).pages
            except Exception:  # noqa: BLE001 - broken files are the extraction tests' job; here they are name-only
                pages = []
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
        parts = rel.split("/")
        project = [parts[1][:4]] if parts[0] == "Projekte" and len(parts) > 2 and parts[1][:4].isdigit() else []
        base = {"kind": "file", "doc_id": rel, "title": f.stem.replace("_", " "), "name": f.name, "path": folder,
                "groups": groups_for(rel, [], rules), "mtime": datetime.fromtimestamp(f.stat().st_mtime, UTC),
                "ext": ext, "source": "demo", "projects": project}
        batch[rel] = ([IndexDoc(key=f"{rel}:0", content="", **base)] if not pages else
                      [IndexDoc(key=f"{rel}:{i}", content=p.text, page=i, page_label=p.label, **base)
                       for i, p in enumerate(pages, 1)])
        texts[rel] = fold(" ".join([base["title"], f.name, folder] + [p.text for p in pages])).lower()
    index.replace_many(batch)
    return {"searcher": Searcher(index), "manifest": manifest, "texts": texts, "groups": batch}


def _ids(searcher, q, groups=EVERY_GROUP, **kw):
    r = searcher.search(q, groups=groups, limit=100, with_norms=False, **kw)
    assert r.error is None, r.error
    return [h.doc_id for h in r.hits]


def test_expected_terms_are_found(demo):
    """Every expected word that really is in a file (as a whole word) finds that file, as a word and as a phrase."""
    s, checked, missed = demo["searcher"], 0, []
    for e in demo["manifest"]:
        if e["needs_ocr"] or e["restricted_to_groups"] or e["path"] not in demo["texts"]:
            continue
        if not demo["groups"][e["path"]][0].groups:
            continue  # no folder rule: nobody may see it
        for term in e["expected_terms"]:
            if not re.search(r"(?<!\w)" + re.escape(fold(term).lower()) + r"(?!\w)", demo["texts"][e["path"]]):
                continue  # the manifest lists project words that are not in every file
            checked += 1
            for q in (term, f'"{term}"'):
                if e["path"] not in _ids(s, f"{q} datei:{_name_word(e['path'])}"):
                    missed.append((q, e["path"]))
    assert checked > 1000
    assert missed == []


def _name_word(path: str) -> str:
    """A word from the file name, to keep each check to a few hits."""
    words = [w for w in re.split(r"[^\wäöüÄÖÜ]+", path.rsplit("/", 1)[-1].rsplit(".", 1)[0]) if len(w) >= 3]
    return f'"{words[0]}"' if words else "*"


def test_restricted_files_follow_the_nas(demo):
    s = demo["searcher"]
    for e in demo["manifest"]:
        allowed = e["restricted_to_groups"]
        if not allowed:
            continue
        word = e["expected_terms"][0]
        assert e["path"] in _ids(s, word, groups=allowed[:1]), e["path"]
        assert e["path"] not in _ids(s, word, groups=["projekte", "lernende", "extern-partner"]), e["path"]
    # Personnel files are invisible to staff, whatever the query.
    for q in ("Lohnliste", "Lohn*", "Lohnlist~", "ordner:Personal", "typ:xlsx", "-Holz", "jahr:2026"):
        assert not [i for i in _ids(s, q, groups=["projekte"]) if i.startswith("_Office/Personal")], q


def test_partner_sees_only_shared_project(demo):
    hits = _ids(demo["searcher"], "Protokoll", groups=["extern-partner"])
    assert hits and all(h.startswith(("Projekte/2402_", "Normen/")) for h in hits)


def test_german_queries_on_demo(demo):
    s = demo["searcher"]
    assert any("2205_MFH_Lindenhof_Oberaegeri" in h for h in _ids(s, "Oberägeri")[:3])
    assert set(_ids(s, "Oberägeri")) == set(_ids(s, "Oberaegeri"))
    assert _ids(s, "Ausführung") and set(_ids(s, "Ausführung")) == set(_ids(s, "Ausfuehrung"))
    assert any(h.endswith("Brandschutzkonzept.pdf") for h in _ids(s, "Konzept"))
    assert any(h.endswith("Brandschutzkonzept.pdf") for h in _ids(s, "Brandschuzkonzept~"))
    nfd_name = unicodedata.normalize("NFD", "Projekte/_Diverses/Notiz Bürogebäude Gestaltungsplan Säntis.docx")
    assert nfd_name in _ids(s, "Bürogebäude")  # the file name is in NFD, as macOS writes it
    assert any("Pfadlänge" in h for h in _ids(s, "Pfadlänge"))


def test_fields_on_demo(demo):
    s = demo["searcher"]
    hits = _ids(s, "projekt:2503 Protokoll")
    assert hits and all(h.startswith("Projekte/2503_") for h in hits)
    hits = _ids(s, "typ:xlsx Kosten")
    assert hits and all(h.endswith(".xlsx") for h in hits)
    hits = _ids(s, "ordner:Protokolle titel:Bausitzung -typ:pdf")
    assert hits and all("/07_Protokolle/" in h and h.endswith(".docx") for h in hits)
    hits = _ids(s, "Holz ODER Beton")
    assert set(_ids(s, "Holz")) | set(_ids(s, "Beton")) >= set(hits)


def test_norm_files_cite_page(demo):
    r = demo["searcher"].search('"TEST 901" Brandschutz', groups=EVERY_GROUP)
    # Ranking is by where and how often the words occur (Mike: text > name > path), so the Brandschutzkonzept files,
    # which cite TEST 901 and say Brandschutz more often, come first. The norm file is still found, with its page.
    norm = next(h for h in r.hits if h.name.startswith("TEST_901"))
    assert norm.page_label.startswith("S. ")


def test_searches_are_fast(demo):
    s = demo["searcher"]
    for q in ("Holz", "Konzept", "Brand*", "*schutz", "Brandschuzkonzept~", '"Hinterlüftete Fassade"', "Fassade NICHT Holz"):
        t0 = time.monotonic()
        s.search(q, groups=EVERY_GROUP)
        assert time.monotonic() - t0 < 1.0, q


