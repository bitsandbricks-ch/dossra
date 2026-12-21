"""Search inside one file: which words count, and how a match is shown."""

from __future__ import annotations

from datetime import UTC, datetime

from dossra.core.models import Document
from dossra.modules import files


def test_search_terms_drop_operators_fields_and_marks():
    assert files.search_terms('Holz UND "EI 30" NICHT beton*') == ["ei 30", "holz", "beton"]
    assert files.search_terms("projekt:2401 Geländer~ (Treppe ODER Rampe)") == ["2401", "geländer", "treppe", "rampe"]
    assert files.search_terms("  ") == []
    assert files.search_terms("a") == []  # single letters would match everywhere


def test_search_terms_fold_macos_umlauts():
    decomposed = "Gela\u0308nder"  # how macOS writes ä in file and folder names
    assert files.search_terms(decomposed) == ["geländer"]


def test_snippet_escapes_text_and_marks_the_match():
    text = "Vorher <script>x</script> und dann Holzelementbau erstellt."
    start = text.index("Holz")
    snip = files._snippet(text, start, start + len("Holzelementbau"))
    assert "<b>Holzelementbau</b>" in snip
    assert "<script>" not in snip and "&lt;script&gt;" in snip


def test_snippet_shortens_long_pages():
    text = "a " * 200 + "Treffer" + " b" * 200
    start = text.index("Treffer")
    snip = files._snippet(text, start, start + 7)
    assert snip.startswith("…") and snip.endswith("…")
    assert len(snip) < 200


def _doc(ext: str) -> Document:
    return Document(name=f"x.{ext}", ext=ext, rel_path=f"a/x.{ext}", ref="r", mtime=datetime.now(UTC), size=1)


def test_preview_kind(monkeypatch):
    monkeypatch.setattr(files, "soffice", lambda: "/usr/bin/soffice")
    assert files.preview_kind(_doc("pdf")) == "pdf"
    assert files.preview_kind(_doc("PDF")) == "pdf"
    assert files.preview_kind(_doc("docx")) == "pdf"
    assert files.preview_source(_doc("docx")) == "converted"
    assert files.preview_kind(_doc("jpg")) == "image"
    assert files.preview_kind(_doc("ifc")) == "model"  # 3D in the browser
    assert files.preview_kind(_doc("dxf")) == "drawing"  # SVG made on the server
    assert files.preview_kind(_doc("dwg")) == "text"  # closed format: name and details only
    assert files.preview_kind(_doc("tif")) == "text"  # browsers cannot show TIFF
    assert files.preview_kind(_doc("mp4")) == "video"
    assert files.preview_kind(_doc("MOV")) == "video"
    assert files.preview_kind(_doc("avi")) == "text"  # browsers cannot play AVI: details only
    monkeypatch.setattr(files, "soffice", lambda: None)
    assert files.preview_kind(_doc("docx")) == "text"  # no LibreOffice: show the extracted text
