"""Extraction over the ARDE demo share, checked against its manifest.json.

Runs only when DOSSRA_DEMO_DIR points at the share (the folder with Projekte/ and Normen/), e.g.

    python3 demo-data/generate.py && DOSSRA_DEMO_DIR=../demo-data/out/ARDE-Demo uv run pytest tests/test_extract_demo.py

The manifest is found next to the share (demo-data/out/manifest.json) or in _dossra/ (the zip). Takes ~2 minutes
with OCR.
"""

import json
import os
import shutil
import unicodedata
from pathlib import Path

import pytest

from dossra.extract import SUPPORTED, ExtractError, extract

ROOT = Path(os.environ.get("DOSSRA_DEMO_DIR", "/nonexistent"))
pytestmark = pytest.mark.skipif(not ROOT.is_dir(), reason="DOSSRA_DEMO_DIR not set")

# Terms the manifest lists for every file of a project (name, place, number). Search finds them through the path and
# the project, not the file content, so they are not checked here.
PATH_LEVEL_KINDS = {"Foto", "Visualisierung", "CAD", "IFC", "Plan", "Baubewilligung", "Rechnung", "Lieferschein"}
# Known gaps in the demo data itself (the term is not in the file): reported to the demo-data thread.
DEMO_DATA_GAPS = {("Normen/TEST-Normen/TEST_902_2025.pdf", "Luftschall"), ("Normen/TEST-Normen/TEST_903_2024.pdf", "Rollstuhl")}
EXPECTED_ERRORS = {"corrupt_file": "PDF nicht lesbar", "encrypted_pdf": "passwortgeschützt",
                   "office_lock_file_ignore": "nicht lesbar"}


def _manifest() -> list[dict]:
    for p in (ROOT.parent / "manifest.json", ROOT.parent / "_dossra" / "manifest.json"):
        if p.exists():
            return json.loads(p.read_text())["files"]
    pytest.skip("manifest.json not found next to the demo share")


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def _find(rel: str) -> Path | None:
    p = ROOT / rel
    if p.exists():
        return p
    if p.parent.is_dir():  # NFD file names, as macOS writes them
        for q in p.parent.iterdir():
            if _norm(q.name) == _norm(p.name):
                return q
    return None


def test_demo_share_expected_terms():
    files = _manifest()
    common: dict[str, set[str]] = {}
    for f in files:
        if f["project"] and f["kind"] not in PATH_LEVEL_KINDS:
            terms = set(f["expected_terms"])
            common[f["project"]] = common[f["project"]] & terms if f["project"] in common else terms
    ocr = shutil.which("tesseract") is not None
    problems = []
    for f in files:
        ext = f["path"].rsplit(".", 1)[-1].lower()
        path = _find(f["path"])
        if path is None or ext not in SUPPORTED or (f["needs_ocr"] and not ocr):
            continue
        try:
            ex = extract(path.read_bytes(), ext, languages="deu+eng")
        except ExtractError as exc:
            want = EXPECTED_ERRORS.get(f["edge_case"])
            if not want or want not in str(exc):
                problems.append(f"{f['path']}: {exc}")
            continue
        if f["edge_case"] in EXPECTED_ERRORS:
            problems.append(f"{f['path']}: expected an error")
            continue
        haystack = _norm(" ".join(p.text for p in ex.pages) + " " + (ex.title or "") + " " + f["path"].replace("_", " "))
        for term in f["expected_terms"]:
            if term in common.get(f["project"], ()) or (f["path"], term) in DEMO_DATA_GAPS:
                continue
            if _norm(term) not in haystack:
                problems.append(f"{f['path']}: '{term}' not found")
    assert not problems, "\n".join(problems)
