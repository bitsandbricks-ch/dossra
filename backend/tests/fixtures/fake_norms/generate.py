"""Generate the fake norm PDFs and register.csv in this folder. See README.md.

    cd backend && uv run python tests/fixtures/fake_norms/generate.py

Everything here is invented. Never put text, titles or numbers of a real standard (SIA, SN, EN, ISO, VKF) into this
file. The topics are harmless office subjects on purpose, so no value can be mistaken for a real building rule.
"""

import csv
import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
SHARE_FOLDER = "Testnormen"  # where the PDFs go on the lab NAS share; file_path in register.csv
PUBLISHER = "Dossra Test (fiktiv)"
NOTICE = "FIKTIVES TESTDOKUMENT – frei erfunden, keine echte Norm"
LICENCE_NOTE = "Fiktives Testdokument, frei erfunden und frei verwendbar. Keine echte Norm."

# kind: "text" (PDF with text), "scan" (image only, needs OCR) or None (register row without a document).
# pages: one list per page after the cover page; the first line is the heading.
NORMS = [
    {
        "code": "TN 101", "edition": "2021", "status": "ersetzt", "kind": "text",
        "title": "Test-Norm Planrollen und Planschränke (Beispiel)",
        "topics": ["Planablage"], "keywords": ["Planrolle", "Planschrank"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm regelt die Ablage von Planrollen in der Muster Architektur AG.",
             "Sie gilt für das Beispielprojekt Haus Muster."],
            ["2 Planrollen", "Eine Planrolle enthält höchstens 12 Pläne.",
             "Jede Planrolle trägt ein gelbes Etikett mit der Projektnummer."],
            ["3 Planschrank", "Der Planschrank steht im Archivraum.",
             "Die oberste Schublade bleibt für laufende Projekte frei."],
        ],
    },
    {
        "code": "TN 101", "edition": "2026", "status": "gültig", "kind": "text",
        "title": "Test-Norm Planrollen und Planschränke (Beispiel)",
        "topics": ["Planablage"], "keywords": ["Planrolle", "Planschrank"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm regelt die Ablage von Planrollen in der Muster Architektur AG.",
             "Sie ersetzt die Ausgabe 2021."],
            ["2 Planrollen", "Eine Planrolle enthält höchstens 8 Pläne.",
             "Jede Planrolle trägt ein blaues Etikett mit der Projektnummer."],
            ["3 Planschrank", "Der Planschrank steht im Archivraum.",
             "Die oberste Schublade bleibt für laufende Projekte frei."],
            ["4 Änderungen gegenüber 2021", "Höchstens 8 statt 12 Pläne pro Planrolle.",
             "Das Etikett ist neu blau statt gelb."],
        ],
    },
    {
        "code": "TN 102", "edition": "2024", "status": "gültig", "kind": "text",
        "title": "Test-Norm Modellbaukarton (Beispiel)",
        "topics": ["Modellbau"], "keywords": ["Modellbaukarton", "Klebstoff"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm beschreibt Karton für Arbeitsmodelle."],
            ["2 Sorten", "Sorte Quarz: weiss, 2 mm dick.", "Sorte Basalt: grau, 3 mm dick.",
             "Sorte Lehm: braun, 4 mm dick."],
            ["3 Verarbeitung", "Der Klebstoff trocknet 25 Minuten.",
             "Schnittkanten werden mit feinem Schleifpapier gebrochen."],
        ],
    },
    {
        "code": "TN 103", "edition": "2023", "status": "gültig", "kind": "scan",
        "title": "Test-Norm Materialmuster im Büro (Beispiel)",
        "topics": ["Materialmuster"], "keywords": ["Musterkoffer", "Materialmuster"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm regelt die Ausleihe von Materialmustern."],
            ["2 Musterkoffer", "Ein Musterkoffer enthält höchstens 15 Materialmuster.",
             "Die Ausleihe dauert höchstens 10 Arbeitstage."],
        ],
    },
    {
        "code": "TN 104", "edition": "2022", "status": "gültig", "kind": "scan", "stamp": "EINGEGANGEN 14.03.2022",
        "title": "Test-Norm Kaffeeküche (Beispiel)",
        "topics": ["Büroordnung"], "keywords": ["Kaffeemaschine", "Bohnenbehälter"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm gilt für die Kaffeeküche der Muster Architektur AG."],
            ["2 Kaffeemaschine", "Die Kaffeemaschine wird jeden Freitag entkalkt.",
             "Der Bohnenbehälter fasst 750 Gramm."],
        ],
    },
    {
        "code": "TN 105", "edition": "2018", "status": "zurückgezogen", "kind": "scan",
        "title": "Test-Norm Zimmerpflanzen im Grossraumbüro (Beispiel)",
        "topics": ["Büroordnung"], "keywords": ["Zimmerpflanze", "Giesskanne"],
        "pages": [
            ["1 Geltungsbereich", "Diese Test-Norm wurde ohne Nachfolgerin zurückgezogen."],
            ["2 Pflege", "Jede Zimmerpflanze erhält pro Woche 3 Deziliter Wasser.",
             "Die Giesskanne steht neben dem Plotter."],
        ],
    },
    {
        "code": "TN 106", "edition": "2027", "status": "Entwurf", "kind": None,
        "title": "Test-Norm Sitzungskekse (Beispiel)",
        "topics": ["Büroordnung"], "keywords": ["Sitzungskekse"],
        "pages": [],
    },
]


def file_name(norm: dict) -> str:
    return f"{norm['code'].replace(' ', '_')}_{norm['edition']}.pdf"


def all_pages(norm: dict) -> list[list[str]]:
    """The cover page plus the content pages. The first line of each page is its heading."""
    cover = [f"{norm['code']}:{norm['edition']}", norm["title"], f"Herausgeber: {PUBLISHER}",
             f"Ausgabe: {norm['edition']}", f"Status: {norm['status']}"]
    return [cover, *norm["pages"]]


def footer(norm: dict, page: int, total: int) -> str:
    return f"{norm['code']}, Ausgabe {norm['edition']}, Seite {page} von {total}"


def text_pdf(norm: dict) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)  # invariant: same bytes on every run
    c.setTitle(f"{norm['code']}:{norm['edition']} {norm['title']}")
    c.setAuthor(PUBLISHER)
    c.setSubject(NOTICE)
    pages = all_pages(norm)
    for number, (heading, *lines) in enumerate(pages, start=1):
        c.setFont("Helvetica-Bold", 18)
        c.drawString(60, 750, heading)
        c.setFont("Helvetica", 12)
        for i, line in enumerate(lines):
            c.drawString(60, 710 - i * 24, line)
        c.setFont("Helvetica-Bold", 10)
        c.drawString(60, 60, NOTICE)
        c.setFont("Helvetica", 10)
        c.drawString(60, 42, footer(norm, number, len(pages)))
        c.showPage()
    c.save()
    return buf.getvalue()


def scan_page(norm: dict, number: int, total: int) -> Image.Image:
    """One page as a picture, slightly tilted, blurred and noisy like a scan (A4 at 150 dpi)."""
    heading, *lines = all_pages(norm)[number - 1]
    rng = random.Random(f"{norm['code']} {number}")  # noqa: S311 (not for security)
    bold, regular = ImageFont.truetype("DejaVuSans-Bold.ttf", 38), ImageFont.truetype("DejaVuSans.ttf", 26)
    img = Image.new("L", (1240, 1754), 245)
    d = ImageDraw.Draw(img)
    d.text((110, 160), heading, font=bold, fill=30)
    for i, line in enumerate(lines):
        d.text((110, 250 + i * 55), line, font=regular, fill=30)
    if norm.get("stamp") and number == 1:
        d.rectangle((640, 1090, 1130, 1190), outline=110, width=4)
        d.text((665, 1122), norm["stamp"], font=regular, fill=90)
    d.text((110, 1590), NOTICE, font=regular, fill=30)
    d.text((110, 1635), footer(norm, number, total), font=regular, fill=30)
    img = img.rotate(rng.uniform(-1, 1), resample=Image.Resampling.BICUBIC, fillcolor=245)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    for _ in range(1500):  # specks of dust
        img.putpixel((rng.randrange(1240), rng.randrange(1754)), 120)
    return img


def scan_pdf(norm: dict) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle("Scan")
    total = len(all_pages(norm))
    for number in range(1, total + 1):
        jpg = io.BytesIO()
        scan_page(norm, number, total).save(jpg, "JPEG", quality=50)
        jpg.seek(0)
        c.drawImage(ImageReader(jpg), 0, 0, *A4)
        c.showPage()
    c.save()
    return buf.getvalue()


def register_csv() -> str:
    """One row per edition, in the columns of `dossra seed-norms` (docs/norms.md)."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["code", "edition", "title", "publisher", "status", "topics", "keywords", "pack", "file_path",
                "text_indexed", "licence_note"])
    for n in NORMS:
        path = f"{SHARE_FOLDER}/{file_name(n)}" if n["kind"] else ""
        w.writerow([n["code"], n["edition"], n["title"], PUBLISHER, n["status"], ";".join(n["topics"]),
                    ";".join(n["keywords"]), "eigene", path, "ja" if path else "", LICENCE_NOTE])
    return buf.getvalue()


def main() -> None:
    for norm in NORMS:
        if norm["kind"] == "text":
            (HERE / file_name(norm)).write_bytes(text_pdf(norm))
        elif norm["kind"] == "scan":
            (HERE / file_name(norm)).write_bytes(scan_pdf(norm))
    (HERE / "register.csv").write_text(register_csv(), encoding="utf-8")


if __name__ == "__main__":
    main()
