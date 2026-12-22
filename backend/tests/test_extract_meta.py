"""Facts for the details panel (extract/meta.py): author, program, page format, plan title block, Office counts,
photo facts, word count and language."""

import io

from test_extract import make_docx, make_pdf, make_pptx, make_xlsx

from dossra.extract import extract
from dossra.extract.base import Page
from dossra.extract.meta import iso_date, language, page_format, pdf_date, plan_info, text_facts


def test_page_format_a_sizes_and_others():
    assert page_format(595, 842) == "A4 hoch"
    assert page_format(842, 595) == "A4 quer"
    assert page_format(2384, 1684) == "A1 quer"
    assert page_format(1190, 2551) == "420 × 900 mm"
    assert page_format(0, 10) is None


def test_plan_title_block():
    text = "Muster Architektur AG\nGrundriss EG\nPlan-Nr. 2417-AR-201\nMassstab 1:100\nIndex C\ngez. ML"
    assert plan_info(text) == {"plan_number": "2417-AR-201", "scale": "1:100", "plan_index": "C"}
    assert plan_info("Massstab 1 : 50") == {"scale": "1:50"}
    # "Index" alone is too common in other documents to count.
    assert plan_info("Siehe Index C im Anhang") == {}


def test_dates():
    assert pdf_date("D:20250312094500+01'00'") == "2025-03-12"
    assert pdf_date("D:2025") == "2025-01-01"
    assert pdf_date("garbage") is None
    assert iso_date("2025:09:20 10:15:00") == "2025-09-20"
    assert iso_date("2025-13-01") is None


def test_language_and_words():
    de = [Page("S. 1", "Die Wände werden mit Holz erstellt und sind nicht tragend. Das ist für den Bau der Halle " * 3)]
    fr = [Page("S. 1", "Les murs sont en bois et la façade est pour le bâtiment. Il est dans la zone avec des " * 3)]
    assert language(de) == "Deutsch" and language(fr) == "Französisch"
    assert language([Page("S. 1", "211.001 Baustelle 162 m2")]) is None
    assert text_facts([Page("S. 1", "Fenster Holz-Metall liefern 335 gl")]) == {"words": 5}


def test_pdf_facts_and_plan():
    from reportlab.lib.pagesizes import A1, landscape
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(A1))
    c.setAuthor("Bauleitung")
    c.setCreator("Archicad 27")
    for i, line in enumerate(["Grundriss EG", "Plan-Nr. 2417-AR-201", "Massstab 1:100", "Index C"]):
        c.drawString(72, 400 - i * 16, line)
    c.showPage()
    c.save()
    m = extract(buf.getvalue(), "pdf", ocr=False).meta
    assert m["author"] == "Bauleitung" and m["program"] == "Archicad 27"
    assert m["page_format"] == "A1 quer" and m["created"]
    assert m["plan_number"] == "2417-AR-201" and m["scale"] == "1:100" and m["plan_index"] == "C"
    # An A4 letter that mentions 1:100 is not a plan.
    m = extract(make_pdf(["Wir senden die Pläne im Massstab 1:100."]), "pdf", ocr=False).meta
    assert m["page_format"] == "A4 hoch" and "scale" not in m


def test_office_facts():
    import docx

    d = docx.Document()
    d.add_paragraph("Bemusterung Küche")
    d.core_properties.author = "L. Muster"
    d.core_properties.last_modified_by = "P. Beispiel"
    d.core_properties.revision = 14
    buf = io.BytesIO()
    d.save(buf)
    m = extract(buf.getvalue(), "docx", ocr=False).meta
    assert m["author"] == "L. Muster" and m["last_modified_by"] == "P. Beispiel" and m["revision"] == "14"
    assert "comments" not in m and "tracked_changes" not in m
    assert extract(make_docx(["Text"]), "docx", ocr=False).meta.get("created")

    m = extract(make_xlsx({"Kosten": [["BKP", "Betrag"], [211, 1250], [221, "=B2*2"]], "Termine": [["Start"]]}),
                "xlsx", ocr=False).meta
    assert m["sheets"] == ["Kosten", "Termine"] and m["rows"] == 4 and m["formulas"] == 1

    m = extract(make_pptx(["Wettbewerb", "Konzept"], notes="Sprechtext"), "pptx", ocr=False).meta
    assert m["slides"] == 2 and m["notes"] == 1 and m["slide_titles"] == ["Wettbewerb", "Konzept"]


def test_photo_facts():
    from PIL import Image

    img = Image.new("RGB", (64, 48), "white")
    exif = img.getexif()
    exif[0x010F] = "Apple"
    exif[0x0110] = "iPhone 14"
    exif[0x0132] = "2024:05:14 10:15:00"
    sub = exif.get_ifd(0x8769)
    sub.update({0x829A: 1 / 120, 0x829D: 1.5, 0x8827: 50, 0xA434: "26 mm f/1.5"})
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (47.0, 0.0, 0.0), 3: "E", 4: (8.0, 36.0, 0.0)})
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    m = extract(buf.getvalue(), "jpg", ocr=False).meta
    assert m == {"camera": "Apple iPhone 14", "lens": "26 mm f/1.5", "exposure": "1/120 s · f/1.5 · ISO 50",
                 "taken": "2024-05-14", "gps": "47.000000, 8.600000", "pixels": "64 × 48"}


def test_camera_name_does_not_repeat_the_maker_and_placeholder_programs_are_dropped():
    from dossra.extract.image import photo_facts

    assert photo_facts(["Kamera: Canon", "Modell: Canon EOS R6"])["camera"] == "Canon EOS R6"
    buf = io.BytesIO()
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(595, 842)
    w.add_metadata({"/Producer": "(unspecified)"})
    w.write(buf)
    assert "program" not in extract(buf.getvalue(), "pdf", ocr=False).meta
