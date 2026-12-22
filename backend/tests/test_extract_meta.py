"""Facts for the details panel (extract/meta.py): author, program, page format, plan title block, Office counts,
photo facts, word count and language; scans, IFC, DXF, videos, e-mail, ZIP and CSV."""

import io

import pytest
from test_extract import make_docx, make_pdf, make_pptx, make_xlsx

from dossra.extract import ExtractError, extract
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


# --- scans, IFC, DXF, videos ---------------------------------------------------------------------------------------

def test_ocr_facts_name_the_ocr_pages_and_the_garbled_ones():
    from dossra.extract.meta import looks_garbled, ocr_facts

    good = "Protokoll der Bausitzung vom 12. März 2025, anwesend Bauherr, Architektin und Bauleitung."
    bad = "~# ]|| ;; 4_ ^^ |' ., ~~ %% \\\\ }{ ¦¦ =/ <> ** ++"
    assert not looks_garbled(good) and looks_garbled(bad)
    pages = [Page("S. 1", good), Page("S. 2", bad), Page("S. 3", good)]
    assert ocr_facts(pages, [2, 3]) == {"ocr_pages": ["S. 2", "S. 3"], "uncertain_pages": ["S. 2"]}
    assert ocr_facts(pages, []) == {}


def test_ifc_facts_schema_program_project_and_counts():
    from test_extract import IFC

    data = IFC.replace("FILE_NAME('test.ifc','2026-12-21T10:00:00',(''),(''),'','','');",
                       "FILE_NAME('test.ifc','2026-12-21T10:00:00',(''),(''),'IFC export','Archicad 27','');")
    data = data.replace("#7=", "#8=IFCBUILDING('5YvctVUKr0kugbFTf53O9L',$,'Kindergarten',$,$,$,$,$,.ELEMENT.,$,$,$);\n"
                               "#9=IFCWALL('6YvctVUKr0kugbFTf53O9L',$,'Wand-002',$,$,$,$,$,$);\n"
                               "#10=IFCDOOR('7YvctVUKr0kugbFTf53O9L',$,'T-01',$,$,$,$,$,$);\n#7=")
    m = extract(data.encode(), "ifc").meta
    assert m == {"schema": "IFC4", "program": "Archicad 27", "project": "2402 Doppelkindergarten Brunnen",
                 "building": "Kindergarten", "storeys": 1, "spaces": 1, "elements": 3,
                 "element_types": ["Wände 2", "Türen 1"]}


def test_dxf_facts_version_units_layers_blocks_and_title_block():
    from test_extract_dxf import _dxf

    m = extract(_dxf(), "dxf").meta
    assert m["version"] == "R2010" and m["layers"] == 1 and m["layer_names"] == ["A-RAUM-NAME"]
    assert m["blocks"] == ["PLANKOPF"]
    assert m["scale"] == "1:100"  # from the paper space layout


def test_video_facts_from_the_videoinfo_lines():
    from dossra.extract.video import video_facts

    lines = ["Dauer: 1:02", "Auflösung: 1920 x 1080 (Full HD)", "Aufgenommen: 20.09.2025 10:15",
             "Kamera: Apple iPhone 15 Pro", "GPS: 46.993000, 8.605000"]
    assert video_facts(lines, {"format": {"duration": "62.4"}}) == {
        "duration": 62, "pixels": "1920 × 1080", "taken": "2025-09-20", "camera": "Apple iPhone 15 Pro",
        "gps": "46.993000, 8.605000"}


# --- e-mail, ZIP, CSV -----------------------------------------------------------------------------------------------

EML = """From: Anna Muster <anna@example.ch>
To: Bauleitung <bauleitung@example.ch>, beat@example.ch
Cc: Anna Muster <anna@example.ch>
Subject: =?utf-8?q?Fenster_Lieferung_Gr=C3=BCnhof?=
Date: Tue, 14 May 2024 10:15:00 +0200
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="b1"

--b1
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: 8bit

Die Fenster kommen am Freitag. Bitte Kran reservieren.
--b1
Content-Type: application/pdf
Content-Disposition: attachment; filename="Lieferschein 2417.pdf"
Content-Transfer-Encoding: base64

JVBERi0xLjQK
--b1--
"""


def test_eml_gives_sender_recipients_subject_date_attachments_and_text():
    ex = extract(EML.encode(), "eml")
    assert ex.meta == {"sender": "Anna Muster", "recipients": ["Bauleitung", "beat@example.ch", "Anna Muster"],
                       "subject": "Fenster Lieferung Grünhof", "sent": "2024-05-14",
                       "attachments": ["Lieferschein 2417.pdf"]}
    text = ex.pages[0].text
    assert "Betreff: Fenster Lieferung Grünhof" in text and "Kran reservieren" in text
    assert "Anhänge: Lieferschein 2417.pdf" in text
    assert ex.title == "Fenster Lieferung Grünhof"


def test_html_only_eml_and_a_file_that_is_no_mail():
    html = ("From: a@example.ch\nSubject: Termin\nContent-Type: text/html; charset=utf-8\n\n"
            "<p>Sitzung <b>Mittwoch</b></p>")
    assert "Sitzung Mittwoch" in extract(html.encode(), "eml").pages[0].text
    with pytest.raises(ExtractError):
        extract(b"just some words, not an e-mail at all", "eml")


def test_zip_lists_names_and_counts_without_unpacking():
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Plaene/Grundriss EG.pdf", b"x" * 1000)
        z.writestr("Plaene/Schnitt A-A.pdf", b"y" * 500)
        z.writestr("Fotos/2024/IMG_0001.jpg", b"z" * 200)
        z.writestr("Liesmich.txt", b"hallo")
        z.writestr("__MACOSX/Plaene/._Grundriss EG.pdf", b"junk")
    ex = extract(buf.getvalue(), "zip")
    assert ex.meta == {"files": 4, "folders": 3, "unpacked_bytes": 1705, "contents": ["Plaene (2)", "Fotos (1)"]}
    assert "Plaene/Grundriss EG.pdf" in ex.pages[0].text and "__MACOSX" not in ex.pages[0].text
    with pytest.raises(ExtractError):
        extract(b"PK\x03\x04 broken", "zip")


def test_csv_facts_delimiter_encoding_rows_and_columns():
    data = "Raum;Fläche m²;Geschoss\nGruppenraum;64;EG\nBüro;18;OG\n".encode("cp1252")
    m = extract(data, "csv").meta
    assert m == {"rows": 2, "columns": 3, "delimiter": "Semikolon", "encoding": "Windows-1252",
                 "column_names": ["Raum", "Fläche m²", "Geschoss"]}
    assert extract(b"a,b\n1,2\n", "csv").meta["delimiter"] == "Komma"
    assert extract(b"nur eine Spalte\nzwei\n", "csv").meta == {"rows": 2, "encoding": "UTF-8"}
