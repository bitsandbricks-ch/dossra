"""File type from the content, not only the name (extract/filetype.py)."""

from __future__ import annotations

import pytest

from dossra.extract import SUPPORTED, filetype
from dossra.extract.filetype import detect, looks_like_text, resolve

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
BINARY = bytes(range(256)) * 8
DWG = b"AC1032" + b"\x00\x00\x00\x00\x01\x02\x03" * 100


def test_plain_text_is_text_in_utf8_and_windows_encoding():
    assert looks_like_text("Besprechung Fassade: Holzelementbau, Brüstung".encode())
    assert looks_like_text("Gemäss Plan, Grösse 3 m²".encode("cp1252"))
    assert not looks_like_text(BINARY)
    assert not looks_like_text(b"")


@pytest.mark.parametrize("libmagic", [True, False])
def test_detect_with_and_without_libmagic(monkeypatch, libmagic):
    if not libmagic:
        monkeypatch.setattr(filetype, "_magic", None)
    elif filetype._magic is None:
        pytest.skip("libmagic is not installed")
    assert detect(PDF) == "pdf"
    assert detect(b"2026-12-21 08:00 sync started\n2026-12-21 08:01 412 files\n") == "text"
    assert detect(BINARY) == "binary"
    assert detect(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + BINARY) == "jpg"


def test_a_txt_file_is_read_as_text():
    assert resolve("txt", b"Notiz zur Sitzung", SUPPORTED) == ("txt", None)


def test_a_log_without_extension_is_read_as_text():
    assert resolve("", b"2026-12-21 08:00 sync started\n", SUPPORTED) == ("txt", None)
    assert resolve("1", b"rotated log line\n", SUPPORTED) == ("txt", None)


def test_a_binary_file_named_txt_is_not_read_and_says_why():
    as_ext, note = resolve("txt", BINARY, SUPPORTED)
    assert as_ext is None
    assert note == "Endung .txt, Inhalt ist Binärdatei, kein Text"


def test_a_pdf_with_the_wrong_name_is_read_as_pdf_and_noted():
    assert resolve("txt", PDF, SUPPORTED) == ("pdf", "Endung .txt, Inhalt ist PDF: als PDF gelesen")
    assert resolve("", PDF, SUPPORTED) == ("pdf", None)  # no extension: nothing wrong, just read it


def test_a_pdf_that_is_really_a_zip_is_a_problem():
    assert resolve("pdf", b"PK\x03\x04" + BINARY, SUPPORTED) == (None, "Endung .pdf passt nicht zum Inhalt (ZIP-Archiv)")


def test_a_dwg_stays_name_only_without_a_note():
    assert resolve("dwg", DWG, SUPPORTED) == (None, None)


def test_an_empty_file_is_left_to_extract():
    assert resolve("txt", b"", SUPPORTED) == ("txt", None)
