"""Extraction without OCR: every format, broken and protected files, limits. Files are built in the test."""

import datetime as dt
import io
import zipfile

import pytest

from dossra.extract import ExtractError, extract, is_junk_file
from dossra.extract.base import clean
from dossra.extract.ifc import decode_ifc_string
from dossra.extract.ocr import drop_noise, page_ranges
from dossra.extract.pdf import clean_title


def text_of(ex) -> str:
    return "\n".join(p.text for p in ex.pages)


# --- builders ------------------------------------------------------------------------------------------------------

def make_pdf(pages: list[str], title: str | None = None) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    if title:
        c.setTitle(title)
    for text in pages:
        y = 750
        for line in text.split("\n"):
            c.drawString(72, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


def encrypt_pdf(data: bytes, user_password: str, owner_password: str = "owner") -> bytes:  # noqa: S107 - test file
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    for p in PdfReader(io.BytesIO(data)).pages:
        w.add_page(p)
    w.encrypt(user_password=user_password, owner_password=owner_password, algorithm="AES-128")
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def make_docx(paragraphs: list[str], *, table=None, page_break_after: int | None = None, header: str | None = None,
              title: str | None = None) -> bytes:
    import docx
    from docx.enum.text import WD_BREAK

    d = docx.Document()
    for i, t in enumerate(paragraphs):
        para = d.add_paragraph(t)
        if page_break_after is not None and i == page_break_after:
            para.add_run().add_break(WD_BREAK.PAGE)
    if table:
        tb = d.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, v in enumerate(row):
                tb.cell(r, c).text = v
    if header:
        d.sections[0].header.paragraphs[0].text = header
    if title:
        d.core_properties.title = title
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_xlsx(sheets: dict[str, list[list]]) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_pptx(slides: list[str], *, grouped: str | None = None, notes: str | None = None) -> bytes:
    from pptx import Presentation
    from pptx.util import Cm

    prs = Presentation()
    for i, t in enumerate(slides):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = t
        if grouped and i == 0:
            g = s.shapes.add_group_shape()
            g.shapes.add_textbox(Cm(1), Cm(5), Cm(5), Cm(2)).text_frame.text = grouped
        if notes and i == 0:
            s.notes_slide.notes_text_frame.text = notes
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


IFC = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');
FILE_NAME('test.ifc','2026-12-21T10:00:00',(''),(''),'','','');
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('0YvctVUKr0kugbFTf53O9L',$,'2402 Doppelkindergarten Brunnen',$,$,$,$,$,$);
#2=IFCSITE('1YvctVUKr0kugbFTf53O9L',$,'Grundst\\X2\\00FC\\X0\\ck',$,$,$,$,$,.ELEMENT.,$,$,$,$,$);
#3=IFCBUILDINGSTOREY('2YvctVUKr0kugbFTf53O9L',$,'EG',$,$,$,$,$,.ELEMENT.,0.);
#4=IFCSPACE('3YvctVUKr0kugbFTf53O9L',$,'0.01','Gruppenraum',$,$,$,
  'Gruppenraum',.ELEMENT.,.INTERNAL.,$);
#5=IFCPROPERTYSINGLEVALUE('FireRating',$,IFCLABEL('EI 30'),$);
#6=IFCWALL('4YvctVUKr0kugbFTf53O9L',$,'Wand-001',$,$,$,$,$,$);
#7=IFCMATERIAL('Brettsperrholz',$,$);
ENDSEC;
END-ISO-10303-21;
"""


# --- PDF -----------------------------------------------------------------------------------------------------------

def test_pdf_pages_and_title():
    data = make_pdf(["Baubeschrieb Seite eins mit Holzfassade und Lärche", "Brandschutz Seite zwei: Treppenhaus EI 30"],
                    title="Baubeschrieb MFH Schöntal")
    ex = extract(data, "pdf", ocr=False)
    assert [p.label for p in ex.pages] == ["S. 1", "S. 2"]
    assert "Holzfassade" in ex.pages[0].text and "EI 30" in ex.pages[1].text
    assert ex.title == "Baubeschrieb MFH Schöntal"
    assert not ex.ocr_used and ex.note is None


def test_pdf_password_protected_gives_german_error():
    data = encrypt_pdf(make_pdf(["Offerte vertraulich mit genug Text auf der Seite"]), user_password="demo")  # noqa: S106
    with pytest.raises(ExtractError, match="passwortgeschützt"):
        extract(data, "pdf")


def test_pdf_with_only_owner_password_is_read():
    """Copy/print protection only: opens with an empty password, so the text is searchable."""
    data = encrypt_pdf(make_pdf(["Werkvertrag Baumeisterarbeiten mit Rügefrist"]), user_password="")
    ex = extract(data, "pdf", ocr=False)
    assert "Rügefrist" in text_of(ex)


@pytest.mark.parametrize("data", [
    b"%PDF-1.7\n1 0 obj << /Type /Catalog",          # upload stopped half way
    b"%PDF-1.4\n" + b"\x00\xff" * 500,                # garbage
    b"<html>not a pdf</html>",                        # wrong extension
])
def test_pdf_broken_gives_german_error(data):
    with pytest.raises(ExtractError, match="PDF nicht lesbar"):
        extract(data, "pdf")


def test_pdf_truncated_real_file():
    data = make_pdf(["Text " * 50] * 3)
    with pytest.raises(ExtractError, match="PDF nicht lesbar"):
        extract(data[: len(data) // 3], "pdf")


def test_pdf_scan_without_ocr_has_note():
    data = make_pdf(["", "Zweite Seite mit genügend echtem Text darauf"])
    ex = extract(data, "pdf", ocr=False)
    assert ex.pages[0].text == "" and "Texterkennung" in (ex.note or "")


def test_pdf_junk_titles_are_dropped():
    assert clean_title("Microsoft Word - Dokument1.docx") is None
    assert clean_title("Unbenannt") is None
    assert clean_title("Plan.pdf") is None
    assert clean_title("  Brandschutzkonzept  ") == "Brandschutzkonzept"


# --- Word ----------------------------------------------------------------------------------------------------------

def test_docx_text_table_header_title():
    data = make_docx(["Honorarofferte für das MFH Schöntal", "Leistungen nach SIA 102"],
                     table=[["Raum", "Fläche"], ["Gruppenraum", "64 m²"]], header="ARDE Architektur AG",
                     title="Honorarofferte")
    ex = extract(data, "docx")
    t = text_of(ex)
    assert "Honorarofferte für das MFH Schöntal" in t
    assert "Gruppenraum | 64 m²" in t
    assert "ARDE Architektur AG" in t
    assert ex.title == "Honorarofferte"
    assert [p.label for p in ex.pages] == ["Dokument"]


def test_docx_page_breaks_give_pages():
    data = make_docx(["Seite eins Text", "Seite zwei Text"], page_break_after=0, header="Kopfzeile Büro")
    ex = extract(data, "docx")
    assert [p.label for p in ex.pages][:2] == ["S. 1", "S. 2"]
    assert "Seite eins" in ex.pages[0].text and "Seite zwei" in ex.pages[1].text
    assert "Kopfzeile Büro" in ex.pages[-1].text


def test_docx_text_box_is_found_once():
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    box = '<w:txbxContent><w:p><w:r><w:t>Planstempel Revision B</w:t></w:r></w:p></w:txbxContent>'
    body = (f'<w:document xmlns:w="{w}" xmlns:mc="{mc}"><w:body><w:p><w:r><w:t>Anker</w:t></w:r><w:r>'
            f'<mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent>'
            f'</w:r></w:p></w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", body)
    ex = extract(buf.getvalue(), "docx")
    assert text_of(ex).count("Planstempel Revision B") == 1


def test_office_lock_file_and_garbage():
    with pytest.raises(ExtractError, match="Word-Datei nicht lesbar"):
        extract(b"\x0bMike Keller\x00\x00\x00" + b"\x20" * 150, "docx")
    with pytest.raises(ExtractError, match="Excel-Datei nicht lesbar"):
        extract(b"PK\x03\x04 broken zip", "xlsx")


def test_office_password_protected():
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600 + "EncryptedPackage".encode("utf-16-le") + b"\x00" * 64
    for ext, kind in (("docx", "Word-Datei"), ("xlsx", "Excel-Datei"), ("pptx", "PowerPoint-Datei")):
        with pytest.raises(ExtractError, match=f"{kind} ist passwortgeschützt"):
            extract(data, ext)


def test_zip_bomb_is_refused(monkeypatch):
    import dossra.extract.base as base

    monkeypatch.setattr(base, "MAX_UNZIPPED_BYTES", 1000)
    with pytest.raises(ExtractError, match="zu gross"):
        extract(make_docx(["x" * 5000]), "docx")


# --- Excel and PowerPoint ------------------------------------------------------------------------------------------

def test_xlsx_sheets_numbers_dates():
    data = make_xlsx({"Kosten": [["BKP", "Bezeichnung", "Betrag"], [211, "Baumeisterarbeiten", 1250000.0]],
                      "Termine": [["Rohbau", dt.datetime(2026, 3, 1)]]})
    ex = extract(data, "xlsx")
    assert [p.label for p in ex.pages] == ["Blatt Kosten", "Blatt Termine"]
    assert "211 | Baumeisterarbeiten | 1250000" in ex.pages[0].text
    assert "Rohbau | 01.03.2026" in ex.pages[1].text


def test_xlsx_large_is_cut():
    rows = [[f"Position {i}", "Beschrieb mit etwas Text"] for i in range(2000)]
    ex = extract(make_xlsx({"LV": rows}), "xlsx", max_chars=5000)
    assert ex.chars <= 5000 and "nur der Anfang" in (ex.note or "")


def test_pptx_slides_groups_notes():
    data = make_pptx(["Vorprojekt", "Kosten und Termine"], grouped="Text in Gruppe", notes="Sprechernotiz Bauherr")
    ex = extract(data, "pptx")
    assert [p.label for p in ex.pages] == ["Folie 1", "Folie 2"]
    assert "Text in Gruppe" in ex.pages[0].text and "Sprechernotiz" in ex.pages[0].text


# --- IFC, text, images ---------------------------------------------------------------------------------------------

def test_ifc_names_types_properties():
    ex = extract(IFC.encode(), "ifc")
    t = text_of(ex)
    assert "IfcSpace: 0.01 · Gruppenraum" in t
    assert "Grundstück" in t
    assert "FireRating · EI 30" in t
    assert "Brettsperrholz" in t
    assert "Wand-001" not in t and "0YvctVUKr0kugbFTf53O9L" not in t
    assert ex.title == "2402 Doppelkindergarten Brunnen"


def test_ifc_not_step():
    with pytest.raises(ExtractError, match="IFC-Datei nicht lesbar"):
        extract(b"PK\x03\x04 zipped ifc", "ifc")


def test_ifc_string_decoding():
    assert decode_ifc_string("Gel\\X2\\00E4\\X0\\nder") == "Geländer"
    assert decode_ifc_string("Gr\\X\\FCn") == "Grün"
    assert decode_ifc_string("Gr\\S\\|n") == "Grün"
    assert decode_ifc_string("O''Neill") == "O'Neill"


@pytest.mark.parametrize("raw", [
    "Mängelliste Brüstung".encode(),
    "Mängelliste Brüstung".encode("cp1252"),
    "Mängelliste Brüstung".encode("utf-16"),
    "\ufeffMängelliste Brüstung".encode(),
])
def test_text_encodings(raw):
    assert text_of(extract(raw, "csv")) == "Mängelliste Brüstung"


def test_html_tags_removed():
    ex = extract(b"<html><style>p{}</style><p>Baugesuch &amp; Situationsplan</p><script>x()</script></html>", "html")
    assert text_of(ex) == "Baugesuch & Situationsplan"


def test_image_exif_without_ocr():
    from PIL import Image

    img = Image.new("RGB", (64, 48), "white")
    exif = img.getexif()
    exif[0x010E] = "Baufoto Rohbau"
    exif[0x013B] = "Bauleitung"
    exif[0x0132] = "2025:09:20 10:15:00"
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (47.0, 0.0, 0.0), 3: "E", 4: (8.0, 36.0, 0.0)})
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    ex = extract(buf.getvalue(), "jpg", ocr=False)
    t = text_of(ex)
    assert "Beschreibung: Baufoto Rohbau" in t and "Autor: Bauleitung" in t
    assert "Aufgenommen: 20.09.2025 10:15" in t
    assert "GPS: 47.000000, 8.600000" in t
    from dossra.extract import gps_position
    assert gps_position(buf.getvalue()) == pytest.approx((47.0, 8.6))


def _with_iptc(jpeg: bytes, datasets: list[tuple[int, str]]) -> bytes:
    """Add an IPTC block (Photoshop APP13 segment, as Lightroom writes it) to a JPEG."""
    import struct

    iptc = b"".join(b"\x1c\x02" + bytes([ds]) + struct.pack(">H", len(v.encode())) + v.encode() for ds, v in datasets)
    if len(iptc) % 2:
        iptc += b"\x00"
    resource = b"8BIM" + struct.pack(">H", 0x0404) + b"\x00\x00" + struct.pack(">I", len(iptc)) + iptc
    body = b"Photoshop 3.0\x00" + resource
    return jpeg[:2] + b"\xff\xed" + struct.pack(">H", len(body) + 2) + body + jpeg[2:]


def test_image_lens_size_and_iptc():
    from PIL import Image

    img = Image.new("RGB", (640, 480), "white")
    exif = img.getexif()
    exif.get_ifd(0x8769)[0xA434] = "EF16-35mm f/4L IS USM"
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    data = _with_iptc(buf.getvalue(), [(5, "Fassade Süd"), (25, "Holzbau"), (25, "Fassade"), (120, "Nach Montage"),
                                       (90, "Schwyz"), (101, "Schweiz")])
    t = text_of(extract(data, "jpg", ocr=False))
    assert "Objektiv: EF16-35mm f/4L IS USM" in t
    assert "Grösse: 640 x 480 Pixel" in t
    assert "Titel: Fassade Süd" in t and "Stichwörter: Holzbau, Fassade" in t
    assert "Beschreibung: Nach Montage" in t and "Ort: Schwyz" in t and "Land: Schweiz" in t


def test_broken_image_never_crashes():
    ex = extract(b"\xff\xd8\xff not really a jpeg", "jpg", ocr=False)
    assert ex.pages == []


# --- general -------------------------------------------------------------------------------------------------------

def test_empty_and_junk_files():
    assert extract(b"", "pdf").note == "Leere Datei"
    assert extract(b"  \n", "txt").note == "Leere Datei"
    assert "macOS" in extract(b"\x00\x05\x16\x07\x00\x02" + b"\x00" * 100, "pdf").note
    assert "Systemdatei" in extract(b"anything", "xlsx", path="Projekte/~$Bauprogramm.xlsx").note
    assert extract(b"data", "dwg").note == "Nur Dateiname und Ordner durchsuchbar"


def test_is_junk_file():
    assert is_junk_file("a/~$Plan.docx") and is_junk_file("._Plan.pdf") and is_junk_file("x/.DS_Store")
    assert is_junk_file("Thumbs.db") and not is_junk_file("Plan.pdf")


def test_unexpected_library_error_becomes_extract_error(monkeypatch):
    import dossra.extract as ex_mod

    def boom(*a, **k):
        raise KeyError("odd")

    monkeypatch.setattr(ex_mod, "extract_pptx", boom)
    with pytest.raises(ExtractError, match="Datei nicht lesbar"):
        extract(b"PK\x03\x04", "pptx")


def test_limit_applies_to_every_format():
    ex = extract(("Wort " * 10_000).encode(), "txt", max_chars=1000)
    assert ex.chars == 1000 and ex.note


def test_clean():
    assert clean("Gela\u0308nder") == "Geländer"            # macOS decomposed umlaut
    assert clean("Ober\ufb02a\u0308che") == "Oberfläche"     # ligature
    assert clean("Brand-\nschutz") == "Brandschutz"
    assert clean("SIA-\nNorm") == "SIA-\nNorm"              # capital after hyphen: keep
    assert clean("a  \t b\n\n\n\nc") == "a b\n\nc"


def test_page_ranges_and_noise():
    assert page_ranges([1, 2, 3, 7, 9, 10]) == "1-3,7,9-10"
    assert page_ranges([4]) == "4"
    assert drop_noise("|| ~ = ee\nBaubewilligung Nr. 2503\n, . ;") == "Baubewilligung Nr. 2503"
