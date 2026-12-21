"""Files are read by file type, quick ones first, and a plain text file counts as searchable once read.
Uses the database setup of test_files_api.py (needs DOSSRA_TEST_DATABASE_URL)."""

from __future__ import annotations

from datetime import UTC, datetime

import test_files_api as files_api

from dossra.modules.indexing import read_order

pytestmark = files_api.pytestmark
env = files_api.env  # the same database setup as the file page tests


def test_read_order_puts_quick_file_types_first():
    assert [read_order(e) for e in ("dwg", "txt", "csv", "docx", "ifc", "pdf", "jpg", "mp4")] == [0, 1, 1, 2, 2, 3, 4, 4]


def _pending(s, source_id, rel: str, size: int = 10):
    from dossra.core.models import Document

    name = rel.rsplit("/", 1)[-1]
    d = Document(source_id=source_id, ref=rel, rel_path=rel, name=name, ext=name.rsplit(".", 1)[-1] if "." in name else "",
                 size=size, mtime=datetime.now(UTC), groups=["projekte"], status="pending")
    s.add(d)
    s.flush()
    return d


def _read(doc_id) -> None:
    """Read one file and write it to the index, as process_pending does for a batch."""
    from dossra.core.db import session_scope
    from dossra.core.models import Document
    from dossra.modules.indexing import _process_one, push_documents

    status = _process_one(doc_id, meta_only=False)
    with session_scope() as s:
        s.get(Document, doc_id).status = status
        push_documents(s, [doc_id])


def test_pending_files_are_claimed_by_file_type(env):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, Source
    from dossra.modules.indexing import _claim_pending

    with session_scope() as s:
        sid = s.scalars(select(Source.id)).one()
        for rel in ("a/scan.pdf", "a/foto.jpg", "a/notiz.txt", "a/plan.dwg", "a/bericht.docx"):
            _pending(s, sid, rel)
    order = []
    for _ in range(5):
        (doc_id,) = _claim_pending(1)
        with session_scope() as s:
            order.append(s.get(Document, doc_id).ext)
    assert order == ["dwg", "txt", "docx", "pdf", "jpg"]


def test_a_text_file_is_read_and_its_text_found(env, tmp_path):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, Source
    from dossra.modules.indexing import _process_one  # noqa: F401

    (tmp_path / "share/Projekte/2401_Muster/Notiz.txt").write_text("Besprechung: Holzelementbau Fassade", encoding="utf-8")
    with session_scope() as s:
        sid = s.scalars(select(Source.id)).one()
        doc_id = _pending(s, sid, "Projekte/2401_Muster/Notiz.txt").id
    _read(doc_id)
    with session_scope() as s:
        d = s.get(Document, doc_id)
        assert (d.status, d.page_count, d.error) == ("indexed", 1, None)
    hits = env["as"]("mit").get("/api/search", params={"q": "Fassade"}).json()["hits"]
    assert [(h["name"], h["text_searched"]) for h in hits] == [("Notiz.txt", True)]


def test_a_type_without_text_is_marked_name_only(env, tmp_path):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Source
    from dossra.modules.indexing import _process_one  # noqa: F401

    (tmp_path / "share/Projekte/2401_Muster/Fassade_EG.dwg").write_bytes(b"AC1032" + b"\x00\x01\x02\x03" * 200)
    with session_scope() as s:
        sid = s.scalars(select(Source.id)).one()
        doc_id = _pending(s, sid, "Projekte/2401_Muster/Fassade_EG.dwg").id
    _read(doc_id)
    (hit,) = env["as"]("mit").get("/api/search", params={"q": "Fassade"}).json()["hits"]
    assert (hit["text_searched"], hit["text_note"]) == (False, "Nur Dateiname und Ordner durchsuchbar")


def _read_file(env, tmp_path, rel: str, content: bytes):
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, Source
    from dossra.modules.indexing import _process_one  # noqa: F401

    (tmp_path / "share" / rel).write_bytes(content)
    with session_scope() as s:
        sid = s.scalars(select(Source.id)).one()
        doc_id = _pending(s, sid, rel).id
    _read(doc_id)
    with session_scope() as s:
        d = s.get(Document, doc_id)
        return d.status, d.page_count, d.error


def test_a_log_without_extension_is_read_as_text(env, tmp_path):
    log = b"2026-12-21 Sync Fassadenplan fertig\n"
    assert _read_file(env, tmp_path, "Projekte/2401_Muster/sync", log) == ("indexed", 1, None)
    (hit,) = env["as"]("mit").get("/api/search", params={"q": "Fassadenplan"}).json()["hits"]
    assert (hit["name"], hit["text_searched"]) == ("sync", True)


def test_a_binary_file_named_txt_is_a_problem_with_its_reason(env, tmp_path):
    status, pages, error = _read_file(env, tmp_path, "Projekte/2401_Muster/kaputt.txt", bytes(range(256)) * 8)
    assert (status, pages, error) == ("error", 0, "Endung .txt, Inhalt ist Binärdatei, kein Text")
