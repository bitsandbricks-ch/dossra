"""The fake norms in tests/fixtures/fake_norms: page text, OCR and register import with change alerts."""

import csv
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dossra.extract import extract

FOLDER = Path(__file__).parent / "fixtures" / "fake_norms"
ROWS = list(csv.DictReader((FOLDER / "register.csv").open(encoding="utf-8")))

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")
needs_ocr = pytest.mark.skipif(
    shutil.which("tesseract") is None
    or "deu" not in subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout,
    reason="tesseract with German (deu) not installed")


def test_register_rows_are_marked_as_fake_and_match_the_files():
    for row in ROWS:
        assert row["code"].startswith("TN ")
        assert row["title"].endswith("(Beispiel)")
        assert row["publisher"] == "Dossra Test (fiktiv)"
    listed = {Path(row["file_path"]).name for row in ROWS if row["file_path"]}
    assert listed == {p.name for p in FOLDER.glob("*.pdf")}


@pytest.mark.parametrize(("name", "page", "words"), [
    ("TN_101_2021.pdf", 3, "höchstens 12 Pläne"),
    ("TN_101_2026.pdf", 3, "höchstens 8 Pläne"),
    ("TN_102_2024.pdf", 4, "trocknet 25 Minuten"),
])
def test_text_pdf_has_words_edition_and_page_number(name, page, words):
    ex = extract((FOLDER / name).read_bytes(), "pdf", ocr=False)
    code, edition = name.removesuffix(".pdf").rsplit("_", 1)
    text = ex.pages[page - 1].text
    assert words in text
    assert f"{code.replace('_', ' ')}, Ausgabe {edition}, Seite {page} von {len(ex.pages)}" in text
    assert all("FIKTIVES TESTDOKUMENT" in p.text for p in ex.pages)


SCANS = [
    ("TN_103_2023.pdf", "Musterkoffer"),
    ("TN_104_2022.pdf", "Bohnenbehälter"),
    ("TN_105_2018.pdf", "Giesskanne"),
]


@pytest.mark.parametrize(("name", "word"), SCANS)
def test_scan_has_no_text_layer(name, word):
    ex = extract((FOLDER / name).read_bytes(), "pdf", ocr=False)
    assert not any(p.text.strip() for p in ex.pages)


@needs_ocr
@pytest.mark.parametrize(("name", "word"), SCANS)
def test_scan_is_readable_with_ocr(name, word):
    ex = extract((FOLDER / name).read_bytes(), "pdf", languages="deu")
    assert ex.ocr_used
    assert word in ex.pages[2].text
    assert "Seite 3 von 3" in ex.pages[2].text


@needs_database
def test_register_import_links_editions_and_raises_alerts():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from dossra.core.models import Alert, Base, Norm, Project, ProjectNorm
    from dossra.modules import indexing  # noqa: F401  (registers norms.reindex)
    from dossra.modules.norms import import_csv

    data = (FOLDER / "register.csv").read_text(encoding="utf-8")
    engine = create_engine(URL)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        assert import_csv(s, data) == len(ROWS)
        norms = {(n.code, n.edition): n for n in s.scalars(select(Norm).where(Norm.code.like("TN %")))}
        assert norms["TN 101", "2021"].replaced_by_id == norms["TN 101", "2026"].id
        assert norms["TN 106", "2027"].status == "Entwurf" and not norms["TN 106", "2027"].text_indexed

        project = Project(number="9991", name="Haus Muster")
        s.add(project)
        s.flush()
        for key in (("TN 101", "2021"), ("TN 102", "2024"), ("TN 105", "2018")):
            s.add(ProjectNorm(project_id=project.id, norm_id=norms[key].id))
        s.flush()
        import_csv(s, data)
        titles = sorted(s.scalars(select(Alert.title).where(Alert.project_id == project.id)))
        assert titles == ["9991 Haus Muster: TN 101:2021 ist ersetzt durch TN 101:2026",
                          "9991 Haus Muster: TN 105:2018 ist zurückgezogen"]
        s.rollback()
