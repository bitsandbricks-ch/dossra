"""OCR with OCRmyPDF and Tesseract. Skipped when Tesseract (with German) is not installed."""

import io
import shutil
import subprocess

import pytest

from dossra.extract import extract

pytestmark = pytest.mark.skipif(
    shutil.which("tesseract") is None
    or "deu" not in subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout,  # noqa: S607
    reason="tesseract with German (deu) not installed")

FONT = "DejaVuSans.ttf"


def scan_image(lines: list[str], rotate: int = 0):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("L", (1240, 1754), 255)  # A4 at 150 dpi
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(FONT, 42)
    except OSError:
        font = ImageFont.load_default(size=42)
    for i, line in enumerate(lines):
        d.text((110, 180 + i * 80), line, font=font, fill=0)
    return img.rotate(rotate, expand=True, fillcolor=255) if rotate else img


def pdf_with(pages: list) -> bytes:
    """pages: str (text layer) or PIL image (scan)."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for p in pages:
        if isinstance(p, str):
            c.drawString(72, 750, p)
        else:
            b = io.BytesIO()
            p.save(b, "PNG")
            b.seek(0)
            w, h = (595, 842) if p.height > p.width else (842, 595)
            c.setPageSize((w, h))
            c.drawImage(ImageReader(b), 0, 0, w, h)
        c.showPage()
    c.save()
    return buf.getvalue()


SCAN = ["Baubewilligung Gemeinde Brunnen", "Auflagen der Gebäudeversicherung", "Feuerwiderstand Treppenhaus",
        "Die Baubewilligung wird unter folgenden Auflagen erteilt", "Der Baubeginn ist der Gemeinde zu melden",
        "Die Umgebungsgestaltung ist vor Bezug abzuschliessen", "Parkplätze gemäss Parkplatzreglement nachweisen",
        "Rechtsmittel: Beschwerde innert zwanzig Tagen", "Gebühren gemäss Gebührenreglement der Gemeinde"]


def test_scanned_pdf():
    ex = extract(pdf_with([scan_image(SCAN)]), "pdf", languages="deu")
    assert ex.ocr_used
    assert "Baubewilligung" in ex.pages[0].text and "Gebäudeversicherung" in ex.pages[0].text


def test_mixed_pdf_ocrs_only_the_scanned_page():
    data = pdf_with(["Erste Seite mit echtem Text: Brandschutzkonzept Treppenhaus", scan_image(SCAN),
                     "Dritte Seite mit echtem Text: Fluchtweg und Rauchabzug"])
    ex = extract(data, "pdf", languages="deu")
    assert ex.ocr_used
    assert ex.pages[0].text.startswith("Erste Seite mit echtem Text")
    assert "Baubewilligung" in ex.pages[1].text
    assert ex.pages[2].text.startswith("Dritte Seite")
    assert ex.meta["ocr_pages"] == ["S. 2"]  # shown as "Texterkennung" on the file page


def test_rotated_scan():
    ex = extract(pdf_with([scan_image(SCAN, rotate=90)]), "pdf", languages="deu")
    assert "Baubewilligung" in ex.pages[0].text


def test_python_fallback_without_ocrmypdf_command(monkeypatch):
    import dossra.extract.ocr as ocr

    real = shutil.which
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None if name == "ocrmypdf" else real(name))
    ex = extract(pdf_with([scan_image(SCAN)]), "pdf", languages="deu")
    assert "Baubewilligung" in ex.pages[0].text


def test_ocr_failure_keeps_text_and_says_so(monkeypatch):
    import dossra.extract.pdf as pdf

    monkeypatch.setattr(pdf, "ocr_pdf", lambda *a, **k: None)
    ex = extract(pdf_with(["Seite mit Text: Werkvertrag Baumeister", scan_image(SCAN)]), "pdf", languages="deu")
    assert "Werkvertrag" in ex.pages[0].text
    assert not ex.ocr_used and "fehlgeschlagen" in ex.note


def test_ocr_page_limit(monkeypatch):
    import dossra.extract.pdf as pdf

    monkeypatch.setattr(pdf, "OCR_MAX_PAGES", 1)
    ex = extract(pdf_with([scan_image(SCAN), scan_image(["Zweite Seite Lieferschein Beton"])]), "pdf", languages="deu")
    assert "Baubewilligung" in ex.pages[0].text and ex.pages[1].text == ""
    assert "ersten 1" in ex.note


def test_image_ocr_and_multipage_tiff():
    buf = io.BytesIO()
    scan_image(SCAN).save(buf, "PNG")
    ex = extract(buf.getvalue(), "png", languages="deu")
    assert ex.ocr_used and "Baubewilligung" in ex.pages[-1].text

    buf = io.BytesIO()
    first, second = scan_image(SCAN), scan_image(["Lieferschein Beton C25/30"])
    first.save(buf, "TIFF", save_all=True, append_images=[second])
    ex = extract(buf.getvalue(), "tif", languages="deu")
    assert [p.label for p in ex.pages] == ["Bildinfo", "S. 1", "S. 2"]  # Bildinfo: pixel size of the first page
    assert "Lieferschein" in ex.pages[2].text


def test_photo_without_text_gives_no_junk():
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 600), (120, 160, 210))
    d = ImageDraw.Draw(img)
    for i in range(0, 800, 40):
        d.line((i, 600, i + 200, 300), fill=(90, 90, 80), width=7)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    ex = extract(buf.getvalue(), "jpg", languages="deu")
    assert ex.pages[0].text == "Grösse: 800 x 600 Pixel"
    assert all(len(p.text) < 20 for p in ex.pages[1:])
