"""The index and sync jobs name every file in the job log with its result, so the Aufgaben page shows what was
read, not only "Fertig". Uses the files of test_duplicates.py (needs DOSSRA_TEST_DATABASE_URL)."""

from __future__ import annotations

import logging
import uuid

import test_duplicates as dup

pytestmark = dup.pytestmark
env = dup.env


def _capture():
    from dossra.core import joblog

    joblog.CaptureHandler.install()
    buf = joblog.JobLogBuffer(job_id=uuid.uuid4(), attempt=1, budget=joblog.MAX_LINES_PER_JOB)
    return buf, joblog.current.set(buf)


def _lines(buf) -> list[tuple[int, str | None, str]]:
    return [(ln.level, ln.event, ln.message) for ln in buf.pending]


def test_each_file_gets_one_line_with_its_result(env):
    from dossra.core import joblog
    from dossra.modules.indexing import _process_one

    buf, token = _capture()
    try:
        for key in ("Projekte/2401_Muster/notiz.txt", "Projekte/2402_Beispiel/modell.pln",
                    "Projekte/2402_Beispiel/leer.txt", "Projekte/2401_Muster/Plaene/plan.pdf"):
            _process_one(env[key], False)
        _process_one(env["Projekte/2401_Muster/notiz.txt"], True)
    finally:
        joblog.current.reset(token)
    lines = _lines(buf)
    assert (logging.INFO, "ok", "Indexiert: Projekte/2401_Muster/notiz.txt · 1 Seite") in lines
    assert (logging.INFO, "ok",
            "Indexiert: Projekte/2402_Beispiel/modell.pln · nur Name und Ordner (.pln wird nicht gelesen)") in lines
    assert (logging.INFO, "ok", "Indexiert: Projekte/2402_Beispiel/leer.txt · Leere Datei") in lines
    level, event, msg = next(x for x in lines if "plan.pdf" in x[2])
    assert level == logging.WARNING and event is None and msg.startswith("Übersprungen: Projekte/2401_Muster/Plaene/plan.pdf · ")
    assert lines[-1][2] == "Indexiert: Projekte/2401_Muster/notiz.txt · nur Rechte oder Ordner geändert, Text unverändert"
    assert buf.warnings == 1  # the skipped file makes the job "Fertig mit Hinweisen"


def test_a_file_that_cannot_be_read_is_an_error_line(env, tmp_path):
    from dossra.core import joblog
    from dossra.core.db import session_scope
    from dossra.core.models import Source
    from dossra.modules.indexing import _process_one

    with session_scope() as s:
        s.get(Source, env["source"]).settings = {"root_path": str(tmp_path / "gone")}  # every read now fails
    buf, token = _capture()
    try:
        _process_one(env["Projekte/2401_Muster/notiz.txt"], False)
    finally:
        joblog.current.reset(token)
    assert [x[2] for x in _lines(buf)] == [
        "Nicht mehr vorhanden: Projekte/2401_Muster/notiz.txt · wird beim nächsten Abgleich entfernt"]


def test_sync_names_new_changed_and_deleted_files_and_counts_the_rest(env, monkeypatch):
    from dossra.core import joblog
    from dossra.modules import indexing

    monkeypatch.setattr(indexing, "SYNC_LINES", 2)
    buf, token = _capture()
    try:
        indexing._log_sync({"Neu": ["c.pdf", "a.pdf", "b.pdf"], "Geändert": ["x.docx"], "Gelöscht": []},
                           unchanged=31204)
    finally:
        joblog.current.reset(token)
    assert [x[2] for x in _lines(buf)] == [
        "Neu: a.pdf", "Neu: b.pdf", "Neu: 1 weitere Datei (nicht einzeln aufgeführt)", "Geändert: x.docx",
        "31'204 Dateien unverändert (nicht neu gelesen)"]


def test_finished_index_job_says_how_many_files_were_indexed_and_skipped():
    from dossra.api.admin_jobs import result_text

    assert result_text({"done": 23, "skipped": 2, "failed": 0, "more": False}) == "23 indexiert, 2 übersprungen"
    assert result_text({"done": 0, "skipped": 0, "failed": 0}) == "0 indexiert"
    assert result_text({"jobs": 0, "sessions": 0, "previews": 3}) == "3 Vorschauen gelöscht"
