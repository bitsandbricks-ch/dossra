#!/usr/bin/env python3
"""Generate the Dossra demo NAS share for Dossra tests.

Usage:
    python3 demo-data/generate.py            # writes demo-data/out/
    python3 demo-data/generate.py --zip      # also writes demo-data/out/Dossra-Demo.zip

Output (demo-data/out/):
    Dossra-Demo/            folder tree to copy onto the NAS share as is
    seed.json             projects, users, access rules for `dossra seed`
    norm-register.csv     register rows for `dossra seed-norms` (no norm text)
    manifest.json         one entry per file with expected search terms

Everything is deterministic (fixed random seed, fixed dates). All content is
fictional and marked DEMODATEN.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import math
import os
import random
import shutil
import unicodedata
import zipfile
import re
import zlib
from pathlib import Path

from docx import Document
from docx.shared import Pt
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pptx import Presentation
from pypdf import PdfReader
from pptx.util import Inches, Pt as PPt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.pdfencrypt import StandardEncryption

import demo_content as C

HERE = Path(__file__).resolve().parent
ROOT_NAME = "Dossra-Demo"
PHASES = ["01_Akquise", "02_Vorprojekt", "03_Bauprojekt", "04_Bewilligung",
          "05_Ausschreibung", "06_Ausfuehrung", "07_Protokolle", "08_Fotos", "09_Plaene"]

rng = random.Random(2512)
MANIFEST: list[dict] = []
CURRENT: dict | None = None  # project being built; writers stamp it into each document
SCAN_TEXT: dict[Path, str] = {}  # text rendered into image-only PDFs (what OCR should find)
OUT: Path
SHARE: Path

# ---------------------------------------------------------------- helpers


def d(s: str) -> dt.date:
    y, m = s.split("-")[:2]
    return dt.date(int(y), int(m), 1)


def add_days(day: dt.date, n: int) -> dt.date:
    return day + dt.timedelta(days=n)


def fmt(day: dt.date) -> str:
    return day.strftime("%d.%m.%Y")


def chf(x: float) -> str:
    return f"CHF {x:,.0f}".replace(",", "'")


def touch(path: Path, day: dt.date) -> None:
    ts = dt.datetime(day.year, day.month, day.day, 10, 0).timestamp()
    os.utime(path, (ts, ts))


def record(path: Path, project: dict | None, kind: str, day: dt.date, terms: list[str],
           ocr: bool = False, restricted: list[str] | None = None, edge: str | None = None,
           norm: dict | None = None) -> None:
    touch(path, day)
    rel = path.relative_to(SHARE).as_posix()
    MANIFEST.append({
        "path": rel,
        "project": project["number"] if project else None,
        "kind": kind,
        "format": path.suffix.lower().lstrip("."),
        "date": day.isoformat(),
        "needs_ocr": ocr,
        "restricted_to_groups": restricted or [],
        "expected_terms": sorted(set(terms)),
        "edge_case": edge,
        **({"norm": norm} if norm else {}),
    })


def ascii_de(s: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("«", '"'), ("»", '"')):
        s = s.replace(a, b)
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (["DejaVuSans-Bold.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "Arial.ttf", "LiberationSans-Regular.ttf"])
    dirs = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation",
            "/System/Library/Fonts/Supplemental", "/Library/Fonts", "C:/Windows/Fonts"]
    for n in names:
        for dd in dirs:
            p = Path(dd) / n
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


def staff(role_word: str) -> str:
    for name, role, *_ in C.USERS:
        if role_word.lower() in role.lower():
            return name
    return C.USERS[0][0]


def project_line() -> str | None:
    p = CURRENT
    return f"Projekt: {p['number']} {p['name']}, {p['address']}, {p['zip']} {p['place']}" if p else None


def lead(p: dict) -> str:
    for name, r in C.PROJECT_ROLES[p["number"]].items():
        if r == "leitung":
            return name
    return C.USERS[0][0]


def site_manager(p: dict) -> str:
    bl = [n for n, r, *_ in C.USERS if "Bauleiter" in r]
    for name in C.PROJECT_ROLES[p["number"]]:
        if name in bl:
            return name
    return lead(p)


# ---------------------------------------------------------------- PDF


STYLES = getSampleStyleSheet()


def _footer(title: str):
    def draw(cv, doc):
        cv.saveState()
        cv.setFont("Helvetica-Bold", 8)
        cv.setFillColor(colors.HexColor("#B00020"))
        cv.drawString(20 * mm, 12 * mm, C.DEMO_NOTICE)
        cv.setFillColor(colors.black)
        cv.setFont("Helvetica", 8)
        cv.drawString(20 * mm, A4[1] - 12 * mm, f"{C.OFFICE} · {C.OFFICE_ADDRESS}")
        cv.drawRightString(A4[0] - 20 * mm, A4[1] - 12 * mm, title[:70])
        cv.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Seite {doc.page}")
        cv.restoreState()
    return draw


def text_pdf(path: Path, title: str, meta: list[tuple[str, str]], sections: list,
             encrypt: str | None = None, page_per_section: bool = False) -> None:
    """sections: list of (heading, body) where body is str, list[str] or {'table': rows}."""
    path.parent.mkdir(parents=True, exist_ok=True)
    enc = StandardEncryption(encrypt, canPrint=1) if encrypt else None
    doc = SimpleDocTemplate(str(path), pagesize=A4, topMargin=22 * mm, bottomMargin=22 * mm,
                            leftMargin=20 * mm, rightMargin=20 * mm, title=title,
                            author=C.OFFICE, subject=C.DEMO_NOTICE, encrypt=enc)
    flow = [Paragraph(title, STYLES["Title"]), Paragraph(C.DEMO_NOTICE, STYLES["Italic"]), Spacer(1, 6)]
    if project_line():
        flow += [Paragraph(project_line(), STYLES["BodyText"]), Spacer(1, 4)]
    if meta:
        t = Table([[k, v] for k, v in meta], colWidths=[45 * mm, 120 * mm])
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
        flow += [t, Spacer(1, 8)]
    for i, (heading, body) in enumerate(sections):
        if page_per_section and i:
            flow.append(PageBreak())
        if heading:
            flow.append(Paragraph(heading, STYLES["Heading2"]))
        if isinstance(body, dict):
            rows = body["table"]
            t = Table(rows, repeatRows=1)
            t.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
            ]))
            flow += [t, Spacer(1, 6)]
        else:
            for para in ([body] if isinstance(body, str) else body):
                flow.append(Paragraph(para, STYLES["BodyText"]))
    doc.build(flow, onFirstPage=_footer(title), onLaterPages=_footer(title))


def render_scan_page(lines: list[str], stamp: str | None, seed: int) -> Image.Image:
    r = random.Random(seed)
    w, h = 1240, 1754  # A4 at 150 dpi
    img = Image.new("L", (w, h), 250)
    dr = ImageDraw.Draw(img)
    y = 120
    for i, line in enumerate(lines):
        big = i == 0
        f = font(34 if big else 24, bold=big)
        dr.text((110, y), line, fill=r.randint(20, 45), font=f)
        y += 56 if big else 38
        if y > h - 220:
            break
    dr.text((110, h - 110), C.DEMO_NOTICE[:95], fill=60, font=font(17))
    if stamp:
        st = Image.new("L", (520, 150), 255)
        sd = ImageDraw.Draw(st)
        sd.rectangle((4, 4, 515, 145), outline=90, width=5)
        sd.text((24, 22), "EINGEGANGEN", fill=90, font=font(40, bold=True))
        sd.text((24, 86), stamp, fill=90, font=font(32))
        st = st.rotate(r.uniform(-8, 8), expand=True, fillcolor=255)
        img.paste(st, (w - 640, h - 480), Image.eval(st, lambda v: 255 - v))
    # scanner look: slight skew, blur, speckle noise, grey border
    img = img.rotate(r.uniform(-1.2, 1.2), resample=Image.BICUBIC, expand=False, fillcolor=235)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    noise = Image.effect_noise((w, h), 18).point(lambda v: 0 if v < 70 else 255)
    img = Image.composite(img, Image.new("L", (w, h), 120), noise.point(lambda v: 255 if v else 0).convert("L"))
    return img


def scan_pdf(path: Path, pages: list[list[str]], stamp: str | None = None) -> None:
    """Image-only PDF (no text layer) to test OCR."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cv = rl_canvas.Canvas(str(path), pagesize=A4)
    cv.setAuthor("Scanner DEMO-MFP")
    cv.setTitle("Scan")
    SCAN_TEXT[path] = "\n".join(
        [ln for page in pages for ln in page] + [C.DEMO_NOTICE[:95]] + (["EINGEGANGEN", stamp] if stamp else []))
    for i, lines in enumerate(pages):
        img = render_scan_page(lines, stamp if i == 0 else None, seed=zlib.crc32(f"{path.name}{i}".encode()))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=55)
        buf.seek(0)
        cv.drawImage(ImageReader(buf), 0, 0, width=A4[0], height=A4[1])
        cv.showPage()
    cv.save()


def plan_pdf(path: Path, p: dict, title: str, rooms: list[tuple[str, float, float, float, float]]) -> None:
    """Vector floor plan on A3 with text layer (room names, areas)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    size = landscape(A3)
    cv = rl_canvas.Canvas(str(path), pagesize=size)
    cv.setTitle(title)
    ox, oy, s = 40 * mm, 50 * mm, 9 * mm  # 1 m = 9 mm (approx 1:111 on screen; labelled 1:100)
    cv.setLineWidth(2.2)
    for name, x, y, w, h in rooms:
        cv.rect(ox + x * s, oy + y * s, w * s, h * s)
        cv.setFont("Helvetica", 9)
        cv.drawCentredString(ox + (x + w / 2) * s, oy + (y + h / 2) * s + 4, name)
        cv.drawCentredString(ox + (x + w / 2) * s, oy + (y + h / 2) * s - 8, f"{w * h:.1f} m²")
    # title block
    bx, by = size[0] - 140 * mm, 15 * mm
    cv.setLineWidth(0.8)
    cv.rect(bx, by, 125 * mm, 45 * mm)
    cv.setFont("Helvetica-Bold", 11)
    cv.drawString(bx + 5 * mm, by + 36 * mm, f"{p['number']} {p['name']}")
    cv.setFont("Helvetica", 9)
    cv.drawString(bx + 5 * mm, by + 29 * mm, title)
    cv.drawString(bx + 5 * mm, by + 23 * mm, f"{p['address']}, {p['zip']} {p['place']}")
    cv.drawString(bx + 5 * mm, by + 17 * mm, f"Massstab 1:100 · Plan-Nr. {p['number']}-{rng.randint(100, 499)}")
    cv.drawString(bx + 5 * mm, by + 11 * mm, C.OFFICE)
    cv.setFillColor(colors.HexColor("#B00020"))
    cv.setFont("Helvetica-Bold", 9)
    cv.drawString(bx + 5 * mm, by + 4 * mm, "DEMODATEN – fiktiver Plan")
    cv.save()


# ---------------------------------------------------------------- Office


def docx_file(path: Path, title: str, paras: list[str], table: list[list[str]] | None = None,
              author: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.core_properties.author = author or C.OFFICE
    doc.core_properties.title = title
    doc.core_properties.comments = C.DEMO_NOTICE
    st = doc.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(10)
    doc.sections[0].header.paragraphs[0].text = f"{C.OFFICE} · {C.OFFICE_ADDRESS}"
    doc.sections[0].footer.paragraphs[0].text = C.DEMO_NOTICE
    doc.add_paragraph("DEMODATEN").runs[0].bold = True
    doc.add_heading(title, level=1)
    if project_line():
        doc.add_paragraph(project_line())
    for para in paras:
        if para.startswith("## "):
            doc.add_heading(para[3:], level=2)
        elif para.startswith("- "):
            doc.add_paragraph(para[2:], style="List Bullet")
        else:
            doc.add_paragraph(para)
    if table:
        t = doc.add_table(rows=0, cols=len(table[0]))
        t.style = "Table Grid"
        for row in table:
            cells = t.add_row().cells
            for c, v in zip(cells, row):
                c.text = str(v)
    doc.save(path)


def xlsx_file(path: Path, sheets: dict[str, list[list]], title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.properties.creator = C.OFFICE
    wb.properties.title = title
    wb.properties.description = C.DEMO_NOTICE
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name[:31]
        ws.append([C.DEMO_NOTICE])
        ws["A1"].font = Font(bold=True, color="B00020")
        ws.append([title])
        ws["A2"].font = Font(bold=True, size=13)
        ws.append([project_line() or ""])
        for i, row in enumerate(rows):
            ws.append(row)
            if i == 0:
                for c in ws[ws.max_row]:
                    c.font = Font(bold=True)
        for col in ws.columns:
            letter = col[0].column_letter
            ws.column_dimensions[letter].width = min(48, max(10, max(len(str(c.value or "")) for c in col[3:] or col) + 2))
    wb.save(path)


def pptx_file(path: Path, title: str, slides: list[tuple[str, list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.core_properties.author = C.OFFICE
    prs.core_properties.title = title
    prs.core_properties.comments = C.DEMO_NOTICE
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = title
    s.placeholders[1].text = f"{C.OFFICE}\n{project_line() or ''}\nDEMODATEN"
    for head, bullets in slides:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = head
        tf = s.placeholders[1].text_frame
        tf.text = bullets[0]
        for b in bullets[1:]:
            tf.add_paragraph().text = b
        box = s.shapes.add_textbox(Inches(0.3), Inches(7.0), Inches(9), Inches(0.4))
        box.text_frame.text = C.DEMO_NOTICE
        box.text_frame.paragraphs[0].runs[0].font.size = PPt(9)
    prs.save(path)


# ---------------------------------------------------------------- images


def _dms(v: float) -> tuple[float, float, float]:
    v = abs(v)
    deg = int(v)
    mins = int((v - deg) * 60)
    sec = round((v - deg - mins / 60) * 3600, 2)
    return (float(deg), float(mins), sec)


def site_photo(path: Path, p: dict, when: dt.datetime, stage: str, idx: int, gps: bool = True) -> None:
    """Procedural site photo (sky, hills, building at a stage) with EXIF and GPS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    r = random.Random(f"{p['number']}-{idx}")
    w, h = 1600, 1200
    img = Image.new("RGB", (w, h))
    dr = ImageDraw.Draw(img)
    top = (r.randint(90, 140), r.randint(150, 190), r.randint(210, 240))
    for y in range(h // 2):
        t = y / (h / 2)
        dr.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - t) + 235 * t) for i in range(3)))
    # mountains (central Switzerland)
    pts = [(0, h // 2)]
    for x in range(0, w + 80, 80):
        pts.append((x, int(h * 0.28 + r.randint(0, 160))))
    pts += [(w, h // 2), (0, h // 2)]
    dr.polygon(pts, fill=(r.randint(90, 120), r.randint(110, 130), r.randint(120, 140)))
    dr.rectangle((0, h // 2, w, h), fill=(r.randint(95, 125), r.randint(120, 145), r.randint(70, 90)))
    # site ground
    dr.polygon([(200, h), (300, int(h * 0.62)), (1300, int(h * 0.62)), (1450, h)], fill=(140, 120, 95))
    bx0, bx1 = 420 + r.randint(-40, 40), 1180 + r.randint(-40, 40)
    base = int(h * 0.66)
    floors = {"Aushub": 0, "Rohbau": 2, "Holzbau": 3, "Fassade": 4, "Innenausbau": 4, "Fertig": 4}[stage]
    fh = 95
    if stage == "Aushub":
        dr.rectangle((bx0, base, bx1, base + 120), fill=(95, 80, 65))
    for f in range(floors):
        y1 = base - f * fh
        col = {"Rohbau": (170, 170, 168), "Holzbau": (196, 160, 110)}.get(stage, (228, 222, 210))
        dr.rectangle((bx0, y1 - fh, bx1, y1), fill=col, outline=(80, 80, 80))
        for wx in range(bx0 + 40, bx1 - 60, 120):
            dr.rectangle((wx, y1 - fh + 22, wx + 60, y1 - 22), fill=(60, 70, 85) if stage != "Rohbau" else (40, 40, 40))
    if stage in ("Rohbau", "Holzbau", "Fassade"):
        dr.line([(bx1 + 80, base), (bx1 + 80, 140)], fill=(230, 180, 20), width=14)  # crane
        dr.line([(bx0 - 200, 150), (bx1 + 260, 150)], fill=(230, 180, 20), width=12)
        for gx in range(bx0 - 20, bx1 + 30, 50):  # scaffold
            dr.line([(gx, base), (gx, base - floors * fh - 20)], fill=(150, 150, 150), width=3)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    dr = ImageDraw.Draw(img)
    dr.rectangle((0, h - 60, w, h), fill=(0, 0, 0))
    dr.text((20, h - 48), f"DEMODATEN · {p['number']} {p['name']} · {stage} · {when:%d.%m.%Y}", fill=(255, 255, 255), font=font(30))

    exif = img.getexif()
    exif[0x010F] = "DemoCam"            # Make
    exif[0x0110] = "DemoCam S1"         # Model
    exif[0x0131] = "Dossra Demo Generator"
    exif[0x013B] = ascii_de(site_manager(p))  # Artist
    exif[0x8298] = "DEMODATEN"          # Copyright
    exif[0x010E] = ascii_de(f"DEMODATEN Baufoto {p['name']} {stage}")  # ImageDescription (ASCII only)
    exif[0x0132] = when.strftime("%Y:%m:%d %H:%M:%S")
    ex = exif.get_ifd(0x8769)
    ex[0x9003] = when.strftime("%Y:%m:%d %H:%M:%S")  # DateTimeOriginal
    ex[0x9004] = when.strftime("%Y:%m:%d %H:%M:%S")
    if gps:
        lat = p["lat"] + r.uniform(-0.0004, 0.0004)
        lon = p["lon"] + r.uniform(-0.0004, 0.0004)
        g = exif.get_ifd(0x8825)
        g[0] = b"\x02\x02\x00\x00"
        g[1] = "N"
        g[2] = _dms(lat)
        g[3] = "E"
        g[4] = _dms(lon)
        g[5] = 0
        g[6] = round(r.uniform(430, 1450), 1)
    img.save(path, "JPEG", quality=78, exif=exif)


# ---------------------------------------------------------------- IFC


def ifc_file(path: Path, p: dict, storeys: int, rooms: list[str]) -> None:
    """Small IFC4 file with site, building, storeys, spaces, walls, slabs and a Pset. Walls, slabs and spaces have
    simple box geometry (extruded rectangles), so the 3D viewer has something to show."""
    path.parent.mkdir(parents=True, exist_ok=True)
    r = random.Random(p["number"])
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"

    def gid():
        return "".join(r.choice(chars) for _ in range(22))

    lines: list[str] = []
    n = [0]

    def add(s: str) -> int:
        n[0] += 1
        lines.append(f"#{n[0]}={s};")
        return n[0]

    def esc(s: str) -> str:
        out = []
        for ch in s:
            if ord(ch) < 128:
                out.append(ch.replace("'", "''"))
            else:
                out.append(f"\\X2\\{ord(ch):04X}\\X0\\")
        return "".join(out)

    person = add("IFCPERSON($,'Demo','Dossra',$,$,$,$,$)")
    org = add("IFCORGANIZATION($,'Muster Architektur AG',$,$,$)")
    po = add(f"IFCPERSONANDORGANIZATION(#{person},#{org},$)")
    app = add(f"IFCAPPLICATION(#{org},'1.0','Dossra Demo Generator','DOSSRA-DEMO')")
    oh = add(f"IFCOWNERHISTORY(#{po},#{app},$,.ADDED.,$,$,$,0)")
    origin = add("IFCCARTESIANPOINT((0.,0.,0.))")
    axis = add(f"IFCAXIS2PLACEMENT3D(#{origin},$,$)")
    ctx = add(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{axis},$)")
    u1 = add("IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)")
    u2 = add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
    u3 = add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
    units = add(f"IFCUNITASSIGNMENT((#{u1},#{u2},#{u3}))")
    proj = add(f"IFCPROJECT('{gid()}',#{oh},'{esc(p['number'] + ' ' + p['name'])}','DEMODATEN',$,$,$,(#{ctx}),#{units})")

    def lp():
        return add(f"IFCLOCALPLACEMENT($,#{axis})")

    zdir = add("IFCDIRECTION((0.,0.,1.))")

    def box_at(x: float, y: float, z: float, dx: float, dy: float, dz: float) -> tuple[int, int]:
        """Placement and shape of a box with its lower corner at (x, y, z), in millimetres."""
        pl = add(f"IFCLOCALPLACEMENT($,#{add(f'IFCAXIS2PLACEMENT3D(#{add(f"IFCCARTESIANPOINT(({x:.1f},{y:.1f},{z:.1f}))")},$,$)')})")
        centre = add(f"IFCAXIS2PLACEMENT2D(#{add(f'IFCCARTESIANPOINT(({dx / 2:.1f},{dy / 2:.1f}))')},$)")
        prof = add(f"IFCRECTANGLEPROFILEDEF(.AREA.,$,#{centre},{dx:.1f},{dy:.1f})")
        solid = add(f"IFCEXTRUDEDAREASOLID(#{prof},#{axis},#{zdir},{dz:.1f})")
        rep = add(f"IFCSHAPEREPRESENTATION(#{ctx},'Body','SweptSolid',(#{solid}))")
        return pl, add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{rep}))")

    lat = _dms(p["lat"])
    lon = _dms(p["lon"])
    site = add(f"IFCSITE('{gid()}',#{oh},'Parzelle {esc(p['place'])}','DEMODATEN',$,#{lp()},$,$,.ELEMENT.,"
               f"({int(lat[0])},{int(lat[1])},{int(lat[2])}),({int(lon[0])},{int(lon[1])},{int(lon[2])}),500.,$,$)")
    addr = add(f"IFCPOSTALADDRESS($,$,$,$,('{esc(p['address'])}'),$,'{esc(p['place'])}','{p['canton']}','{p['zip']}','Schweiz')")
    bld = add(f"IFCBUILDING('{gid()}',#{oh},'{esc(p['name'])}','{esc(p['kind'])}',$,#{lp()},$,$,.ELEMENT.,$,$,#{addr})")
    add(f"IFCRELAGGREGATES('{gid()}',#{oh},$,$,#{proj},(#{site}))")
    add(f"IFCRELAGGREGATES('{gid()}',#{oh},$,$,#{site},(#{bld}))")
    st_ids = []
    names = ["UG"] + ["EG"] + [f"{i}.OG" for i in range(1, storeys)]
    for i, nm in enumerate(names[:storeys + 1]):
        st_ids.append(add(f"IFCBUILDINGSTOREY('{gid()}',#{oh},'{nm}',$,$,#{lp()},$,$,.ELEMENT.,{(i - 1) * 3000}.)"))
    add(f"IFCRELAGGREGATES('{gid()}',#{oh},$,$,#{bld},({','.join('#' + str(s) for s in st_ids)}))")
    fire = add("IFCPROPERTYSINGLEVALUE('FireRating',$,IFCLABEL('EI 30'),$)")
    ext = add("IFCPROPERTYSINGLEVALUE('IsExternal',$,IFCBOOLEAN(.T.),$)")
    pset = add(f"IFCPROPERTYSET('{gid()}',#{oh},'Pset_WallCommon',$,(#{fire},#{ext}))")
    mat = add(f"IFCMATERIAL('{esc('Holz' if 'Holz' in ' '.join(p['tags']) else 'Beton')}',$,$)")
    # Footprint: rooms in a row along x, 5 m deep, 2.7 m high, between 250 mm walls; one 250 mm slab per storey.
    widths = [round(r.uniform(3200, 6500), -2) for _ in rooms]
    length, depth, wall, height = sum(widths) + 500, 5500, 250, 3000
    for si, st in enumerate(st_ids[1:], start=1):
        z = (si - 1) * height
        elems = []
        pl, shape = box_at(0, 0, z - wall, length, depth, wall)
        slab = add(f"IFCSLAB('{gid()}',#{oh},'Decke {names[si]}','DEMODATEN',$,#{pl},#{shape},$,.FLOOR.)")
        x = wall
        for j, room in enumerate(rooms):
            area = round(widths[j] * (depth - 2 * wall) / 1e6, 1)
            pl, shape = box_at(x, wall, z, widths[j], depth - 2 * wall, height - wall - 300)
            x += widths[j]
            sp = add(f"IFCSPACE('{gid()}',#{oh},'{si}.{j + 1:02d}','{esc(room)}',$,#{pl},#{shape},'{esc(room)}',.ELEMENT.,.INTERNAL.,$)")
            q = add(f"IFCQUANTITYAREA('NetFloorArea',$,$,{area},$)")
            eq = add(f"IFCELEMENTQUANTITY('{gid()}',#{oh},'Qto_SpaceBaseQuantities',$,$,(#{q}))")
            add(f"IFCRELDEFINESBYPROPERTIES('{gid()}',#{oh},$,$,(#{sp}),#{eq})")
            elems.append(sp)
        walls = []
        sides = [(0, 0, length, wall), (0, depth - wall, length, wall), (0, 0, wall, depth), (length - wall, 0, wall, depth)]
        for k, (wx, wy, wdx, wdy) in enumerate(sides):
            pl, shape = box_at(wx, wy, z, wdx, wdy, height - wall)
            wl = add(f"IFCWALL('{gid()}',#{oh},'Aussenwand {k + 1}','DEMODATEN',$,#{pl},#{shape},$,.STANDARD.)")
            walls.append(wl)
        add(f"IFCRELDEFINESBYPROPERTIES('{gid()}',#{oh},$,$,({','.join('#' + str(w) for w in walls)}),#{pset})")
        add(f"IFCRELASSOCIATESMATERIAL('{gid()}',#{oh},$,$,({','.join('#' + str(w) for w in walls)}),#{mat})")
        add(f"IFCRELAGGREGATES('{gid()}',#{oh},$,$,#{st},({','.join('#' + str(e) for e in elems)}))")
        add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{gid()}',#{oh},$,$,({','.join('#' + str(w) for w in [*walls, slab])}),#{st})")
    stamp = dt.datetime(2026, 12, 21, 10, 0).strftime("%Y-%m-%dT%H:%M:%S")
    head = ("ISO-10303-21;\nHEADER;\n"
            "FILE_DESCRIPTION(('ViewDefinition [ReferenceView]','DEMODATEN fiktives Modell'),'2;1');\n"
            f"FILE_NAME('{path.name}','{stamp}',('Dossra Demo'),('Muster Architektur AG'),'','Dossra Demo Generator','');\n"
            "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")
    path.write_text(head + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n", encoding="ascii")


# ---------------------------------------------------------------- DXF


def dxf_file(path: Path, p: dict, title: str, rooms: list[tuple[str, float, float, float, float]]) -> None:
    """2D floor plan as DXF (metres): room outlines, room names, and a title block with project, plan and scale."""
    import ezdxf

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2010")
    doc.layers.add("A-WAND", color=7)
    doc.layers.add("A-RAUM-NAME", color=5)
    doc.layers.add("A-PLANKOPF", color=3)
    msp = doc.modelspace()
    for name, x, y, w, h in rooms:
        msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": "A-WAND"})
        msp.add_text(name, height=0.28, dxfattribs={"layer": "A-RAUM-NAME"}).set_placement((x + 0.3, y + h / 2))
        msp.add_text(f"{w * h:.1f} m2", height=0.2, dxfattribs={"layer": "A-RAUM-NAME"}).set_placement((x + 0.3, y + h / 2 - 0.45))
    right = max(x + w for _, x, _, w, _ in rooms)
    lines = [p["number"] + " " + p["name"], title, "Massstab 1:100", "Muster Architektur AG · DEMODATEN"]
    bw = max(9.0, len(lines[0]) * 0.42 * 0.8 + 0.8)  # wide enough for the project name
    bx, by = right - bw, -4.2
    msp.add_lwpolyline([(bx, by), (bx + bw, by), (bx + bw, by + 3.2), (bx, by + 3.2)], close=True, dxfattribs={"layer": "A-PLANKOPF"})
    for i, line in enumerate(lines):
        msp.add_text(line, height=0.42 if i == 0 else 0.3, dxfattribs={"layer": "A-PLANKOPF"}).set_placement((bx + 0.3, by + 2.6 - i * 0.7))
    doc.saveas(path)


# ---------------------------------------------------------------- per project content


def rooms_for(p: dict) -> list[str]:
    if "Kindergarten" in p["name"]:
        return ["Gruppenraum", "Garderobe", "Intensivraum", "WC Kinder", "Materialraum"]
    if "Schulhaus" in p["name"]:
        return ["Klassenzimmer", "Gruppenraum", "Korridor", "WC", "Lehrerzimmer"]
    if "Bank" in p["name"]:
        return ["Kundenzone", "Beratung", "Bancomat", "Backoffice"]
    if "Besucherzentrum" in p["name"]:
        return ["Foyer", "Ausstellungsraum", "Lager"]
    if "Gasthaus" in p["name"]:
        return ["Gaststube", "Küche", "Terrasse", "Anbau", "Lager"]
    return ["Wohnen/Essen", "Küche", "Zimmer 1", "Zimmer 2", "Bad", "Korridor"]


def plan_rooms(p: dict) -> list[tuple[str, float, float, float, float]]:
    names = rooms_for(p)
    out, x, half = [], [0.0, 0.0], (len(names) + 1) // 2
    for i, nm in enumerate(names):
        row = 0 if i < half else 1
        w = rng.choice([3.6, 4.2, 4.8, 5.4, 6.0])
        out.append((nm, x[row], row * 5.0 + (0 if row else 1.4), w, 5.0 if row else 3.6))
        x[row] += w
    corridor_w = max(x)
    out.append(("Korridor / Erschliessung", 0.0, 0.0, corridor_w, 1.4)) if "Korridor" not in names else None
    return out


def cost_rows(p: dict, accuracy: str, factor: float) -> list[list]:
    total = p["volume_chf"] * factor
    rows = [["BKP", "Bezeichnung", "Betrag CHF", "Anteil", "Bemerkung"]]
    for code, label, share in C.BKP:
        if "Holz" not in " ".join(p["tags"]) and code == "214":
            share = 0.02
        amt = round(total * share * rng.uniform(0.85, 1.15), -2)
        rows.append([code, label, amt, round(share, 3), f"Genauigkeit {accuracy}"])
    rows.append(["", "Total Anlagekosten (Demo)", sum(r[2] for r in rows[1:]), "", ""])
    return rows


def meeting_text(p: dict, nr: int, day: dt.date) -> tuple[list[str], list[str]]:
    items = rng.sample(C.MEETING_ITEMS, 5)
    filled, terms = [], ["Bausitzung", "Protokoll"]
    for it in items:
        s = it.format(d=rng.randint(2, 9), firm211=C.FIRMS["211"], firm214=C.FIRMS["214"], firm221=C.FIRMS["221"],
                      firm230=C.FIRMS["230"], w=f"{rng.randint(1, 3)}.{rng.randint(1, 4):02d}",
                      date=fmt(add_days(day, 14)), kw=rng.randint(10, 45), n=rng.randint(2, 6))
        filled.append(s)
        for key in ("Brandabschnitte", "Trittschall", "Föhnsturm", "Absturzsicherung", "Bemusterung",
                    "Hindernisfreiheit", "Akontorechnung", "Aufholprogramm", "Cheminée", "Kranstandort"):
            if key in s:
                terms.append(key)
    return filled, terms


def build_project(p: dict) -> None:
    base = SHARE / "Projekte" / f"{p['number']}_{p['slug']}"
    start, end = d(p["start"]), d(p["end"])
    acq = add_days(start, -rng.randint(300, 420))
    stage_max = {"Bauprojekt": 3, "Ausführung": 7}.get(p["phase"], 9)
    status_today = dt.date(2026, 12, 21)
    for i, ph in enumerate(PHASES, start=1):
        if i <= stage_max or ph in ("08_Fotos", "09_Plaene"):
            (base / ph).mkdir(parents=True, exist_ok=True)
    global CURRENT
    CURRENT = p
    pt = [p["name"], p["place"], p["number"]]
    feat = p["terms"][:3]  # only expected where the document lists them
    L, BL = lead(p), site_manager(p)

    # 01 Akquise
    f = base / "01_Akquise" / f"{p['number']}_Honorarofferte_SIA102.docx"
    fee = round(p["volume_chf"] * rng.uniform(0.11, 0.15), -2)
    docx_file(f, f"Honorarofferte {p['name']}", [
        f"Bauherrschaft: {p['client']}", f"Objekt: {p['kind']}, {p['address']}, {p['zip']} {p['place']}",
        f"Datum: {fmt(acq)}", "## Leistungen",
        *[f"- {s}" for s in p["services"]],
        "## Honorar",
        f"Projektmerkmale: {', '.join(feat)}.",
        f"Geschätzte Baukosten: {chf(p['volume_chf'])}. Honorar pauschal {chf(fee)} exkl. MWST.",
        "Grundlage: Leistungsbeschrieb nach SIA 102 (Register-Verweis, kein Normtext). Gültigkeit 3 Monate.",
        f"Freundliche Grüsse, {L}",
    ], author=L)
    record(f, p, "Offerte", acq, pt + feat + ["Honorarofferte", "Honorar", "SIA 102"])
    if p["partners"]:
        f = base / "01_Akquise" / f"Zusammenarbeitsvereinbarung {p['partners'][0]}.docx"
        docx_file(f, f"Zusammenarbeitsvereinbarung mit {p['partners'][0]}", [
            f"Projekt {p['number']} {p['name']}.", f"Partner: {p['partners'][0]} (Name öffentlich, Inhalt fiktiv).",
            "Aufteilung: Entwurf und Ausführungsplanung gemeinsam, Bauleitung durch Muster Architektur.",
            "Datenablage: gemeinsamer Projektordner auf dem NAS, Zugriff für Gruppe extern.",
        ])
        record(f, p, "Vertrag", add_days(acq, 20), pt + ["Zusammenarbeitsvereinbarung", p["partners"][0]])

    # 02 Vorprojekt
    d2 = add_days(acq, 90)
    if stage_max >= 2:
        f = base / "02_Vorprojekt" / f"{p['number']}_Kostenschaetzung_+-15%.xlsx"
        xlsx_file(f, {"Kostenschätzung": cost_rows(p, "±15 %", 0.94)}, f"Kostenschätzung {p['name']}")
        record(f, p, "Kosten", d2, pt + ["Kostenschätzung", "Baumeisterarbeiten", "BKP"])
        f = base / "02_Vorprojekt" / f"Präsentation Bauherrschaft {p['name']}.pptx"
        pptx_file(f, f"{p['name']} – Vorprojekt", [
            ("Ausgangslage", [f"{p['kind']} in {p['place']}", f"Bauherrschaft: {p['client']}", p["construction"]]),
            ("Konzept", [f"Raumprogramm: {', '.join(rooms_for(p))}", "Ortsbauliche Einbettung", "Merkmale: " + ", ".join(feat)]),
            ("Kosten und Termine", [f"Kostenschätzung ±15 %: {chf(p['volume_chf'] * 0.94)}", f"Baustart geplant {fmt(start)}", f"Bezug geplant {fmt(end)}"]),
        ])
        record(f, p, "Präsentation", add_days(d2, 7), pt + feat + ["Vorprojekt", "Raumprogramm"])
        f = base / "02_Vorprojekt" / "Raumprogramm.xlsx"
        rows = [["Raum", "Anzahl", "Fläche m² (SIA 416 HNF)", "Bemerkung"]] + [[rm, rng.randint(1, 4), round(rng.uniform(8, 60), 1), ""] for rm in rooms_for(p)]
        xlsx_file(f, {"Raumprogramm": rows}, f"Raumprogramm {p['name']}")
        record(f, p, "Raumprogramm", add_days(d2, -10), pt + ["Raumprogramm"] + rooms_for(p)[:2])

    # 03 Bauprojekt
    d3 = add_days(d2, 120)
    if stage_max >= 3:
        for ver, suffix in ((1, "_v1"), (2, "_v2_final")):
            f = base / "03_Bauprojekt" / f"Baubeschrieb{suffix}.pdf"
            text_pdf(f, f"Baubeschrieb {p['name']}", [
                ("Projekt", f"{p['number']} {p['name']}"), ("Ort", f"{p['address']}, {p['zip']} {p['place']} ({p['canton']})"),
                ("Bauherrschaft", p["client"]), ("Version", f"{ver} vom {fmt(add_days(d3, ver * 20))}")], [
                ("Allgemein", f"{p['kind']}. {p['construction']}. Merkmale: {', '.join(feat)}."),
                ("Tragwerk", f"Tragwerk gemäss Ingenieur. Massgebende Normen im Register: {', '.join(n for n in p['norms'] if n.startswith('SIA'))}."),
                ("Fassade", f"Fassadenaufbau mit {p['terms'][0]}. Fenster Holz-Metall, 3-fach Verglasung, U-Wert 0.7 W/m²K (Demo)."),
                ("Brandschutz", "Brandschutzkonzept nach VKF-Brandschutzrichtlinien. Treppenhaus als Fluchtweg mit Feuerwiderstand EI 30."),
                ("Haustechnik", "Wärmeerzeugung mit Luft-Wasser-Wärmepumpe, Fussbodenheizung, Photovoltaik auf dem Dach (Demo)."),
                ("Ausbau", "Bodenbeläge Eiche geölt in Zimmern, Feinsteinzeug in Nasszellen. Wände Abrieb 1 mm, Decken Weissputz."),
            ] + ([("Änderungen gegenüber v1", "Fensterteilung angepasst, Photovoltaik ergänzt.")] if ver == 2 else []))
            record(f, p, "Baubeschrieb", add_days(d3, ver * 20), pt + feat + ["Baubeschrieb", "Wärmepumpe", "Photovoltaik", "EI 30", "Brandschutzkonzept"])
        f = base / "03_Bauprojekt" / f"{p['number']}_Kostenvoranschlag_+-10%.xlsx"
        xlsx_file(f, {"KV BKP": cost_rows(p, "±10 %", 1.0)}, f"Kostenvoranschlag {p['name']}")
        record(f, p, "Kosten", add_days(d3, 45), pt + ["Kostenvoranschlag", "BKP", "Sanitäranlagen"])
        f = base / "03_Bauprojekt" / "Brandschutzkonzept.pdf"
        text_pdf(f, f"Brandschutzkonzept {p['name']}", [("Projekt", f"{p['number']} {p['name']}"), ("QSS", "Qualitätssicherungsstufe 1 (Demo)")], [
            ("Grundlagen", "VKF-Brandschutzvorschriften 2015 (Register-Verweis VKF-BSR 15-15, VKF-BSR 16-15). Demonorm TEST 901 Kapitel 5 für Abbrand."),
            ("Brandabschnitte", "Jede Nutzungseinheit bildet einen Brandabschnitt mit Feuerwiderstand EI 30. Steigzonen geschossweise abgeschottet."),
            ("Fluchtwege", "Fluchtweglänge maximal 35 m (Demo). Treppenhaus mit Rauchabzug."),
            ("Löscheinrichtungen", "Handfeuerlöscher je Geschoss, Wasserlöschposten nicht erforderlich (Demo)."),
        ])
        record(f, p, "Brandschutz", add_days(d3, 50), pt + ["Brandschutzkonzept", "Brandabschnitt", "Fluchtweg", "TEST 901", "VKF-BSR 15-15"])

    # 04 Bewilligung
    d4 = add_days(d3, 75)
    if stage_max >= 4:
        f = base / "04_Bewilligung" / f"Baugesuch {p['municipality']}.pdf"
        text_pdf(f, f"Baugesuch {p['name']}", [("Gemeinde", p["municipality"]), ("Kanton", p["canton"]), ("Eingabe", fmt(d4))], [
            ("Gesuchsteller", p["client"]), ("Projektverfasser", C.OFFICE),
            ("Vorhaben", f"{p['kind']}, {p['address']}, {p['zip']} {p['place']}. Parzelle Nr. {rng.randint(100, 3999)} (fiktiv)."),
            ("Beilagen", ["Situationsplan 1:500", "Grundrisse, Schnitte, Fassaden 1:100", "Energienachweis", "Brandschutzkonzept"]),
        ])
        record(f, p, "Baugesuch", d4, pt + ["Baugesuch", "Situationsplan", "Energienachweis", p["municipality"]])
        f = base / "04_Bewilligung" / "Baubewilligung_Scan.pdf"
        bew = add_days(d4, rng.randint(60, 110))
        scan_pdf(f, [[
            f"Gemeinde {p['municipality']} – Baukommission (DEMO)", "",
            f"Baubewilligung Nr. {p['number']}-{bew.year}", f"Datum: {fmt(bew)}", "",
            f"Bauherrschaft: {p['client']}", f"Bauvorhaben: {p['kind']}", f"Standort: {p['address']}, {p['place']}", "",
            "Die Baubewilligung wird unter folgenden Auflagen erteilt:",
            "1. Die Brandschutzauflagen der kantonalen Gebäudeversicherung sind einzuhalten.",
            "2. Der Baubeginn ist der Gemeinde 10 Tage im Voraus zu melden.",
            "3. Die Umgebungsgestaltung ist vor Bezug abzuschliessen.",
            "4. Parkplätze gemäss Parkplatzreglement nachweisen.", "",
            "Rechtsmittel: Beschwerde innert 20 Tagen (fiktiv).",
            "Gebühren: CHF 3'850.00 (fiktiv)",
        ], ["Seite 2", "", "Auflagen der Fachstellen (DEMO):", "Amt für Umwelt: Entwässerung im Trennsystem.",
            "Gebäudeversicherung: Feuerwiderstand Treppenhaus EI 30.", "Denkmalpflege: keine Einwände."]], stamp=fmt(add_days(bew, 3)))
        record(f, p, "Baubewilligung", add_days(bew, 3), ["Baubewilligung", "Auflagen", "Gebäudeversicherung", "Baukommission", p["municipality"]], ocr=True)

    # 05 Ausschreibung
    d5 = add_days(start, -100)
    if stage_max >= 5:
        offers = [["Unternehmer", "BKP", "Angebot CHF", "Skonto %", "Rabatt %", "Netto CHF", "Rang"]]
        for i, name in enumerate([C.FIRMS["211"], "Zweite Demo Bau AG", "Dritte Beispiel AG"]):
            gross = round(p["volume_chf"] * 0.22 * rng.uniform(0.92, 1.12), -2)
            net = round(gross * 0.97 * 0.98, -2)
            offers.append([name, "211 Baumeisterarbeiten", gross, 2, 3, net, 0])
        for i, row in enumerate(sorted(offers[1:], key=lambda x: x[5]), start=1):
            row[6] = i
        f = base / "05_Ausschreibung" / "Offertvergleich BKP 211 Baumeister.xlsx"
        xlsx_file(f, {"Vergleich": offers}, "Offertvergleich Baumeisterarbeiten")
        record(f, p, "Offertvergleich", d5, pt + ["Offertvergleich", "Baumeisterarbeiten", "Skonto", C.FIRMS["211"]])
        f = base / "05_Ausschreibung" / f"Werkvertrag {C.FIRMS['214' if 'Holz' in ' '.join(p['tags']) else '211']}.docx"
        firm = C.FIRMS['214' if 'Holz' in ' '.join(p['tags']) else '211']
        docx_file(f, f"Werkvertrag {firm}", [
            f"Bauherrschaft: {p['client']}, vertreten durch {C.OFFICE}.", f"Unternehmer: {firm} (fiktiv).",
            f"Werk: Arbeiten für {p['name']}.", "## Vertragsbestandteile",
            "- Werkvertragsurkunde", "- Allgemeine Bedingungen nach SIA 118 (Register-Verweis)", "- Leistungsverzeichnis (NPK)",
            "## Termine", f"Beginn {fmt(start)}, Fertigstellung {fmt(add_days(end, -30))}.",
            "## Garantie", "Rügefrist 2 Jahre, Verjährung 5 Jahre (fiktive Vertragsbestimmung).",
        ])
        record(f, p, "Werkvertrag", add_days(d5, 30), pt + ["Werkvertrag", "Rügefrist", "SIA 118", firm])
        # long multi-page LV for pagination tests
        f = base / "05_Ausschreibung" / "Leistungsverzeichnis_NPK_Demo.pdf"
        lv = [["Pos.", "Beschrieb", "Menge", "Einheit"]]
        for i in range(1, 260):
            lv.append([f"{rng.choice([111, 113, 211, 214, 221, 241])}.{i:03d}", rng.choice([
                "Baustelleneinrichtung erstellen", "Aushub maschinell", "Beton C25/30 für Bodenplatte",
                "Schalung Wände Typ 2", "Holzrahmenwand vorfabriziert", "Fenster Holz-Metall liefern",
                "Abdichtung Flachdach", "Gerüst Fassade", "Dämmung Steinwolle 200 mm", "Hinterlüftete Fassade"]),
                rng.randint(1, 400), rng.choice(["m²", "m³", "m", "St", "gl"])])
        text_pdf(f, f"Leistungsverzeichnis {p['name']}", [("Hinweis", "NPK-Struktur nachgebildet, Texte fiktiv")], [("Positionen", {"table": lv})])
        record(f, p, "Leistungsverzeichnis", add_days(d5, -20), pt + ["Leistungsverzeichnis", "Bodenplatte", "Gerüst"], edge="multi_page")

    # 06 Ausfuehrung
    if stage_max >= 6:
        prog = [["Vorgang", "Start", "Ende", "Unternehmer"]]
        cur = start
        for label, code, days in [("Baustelleninstallation", "1", 10), ("Aushub", "211", 25), ("Rohbau", "211", 90),
                                  ("Holzbau / Montage", "214", 30), ("Fenster", "221", 15), ("Dach", "224", 20),
                                  ("Installationen", "230", 60), ("Innenausbau", "271", 70), ("Umgebung", "421", 25)]:
            prog.append([label, fmt(cur), fmt(add_days(cur, days)), C.FIRMS.get(code, "Diverse")])
            cur = add_days(cur, int(days * 0.8))
        f = base / "06_Ausfuehrung" / "Bauprogramm.xlsx"
        xlsx_file(f, {"Bauprogramm": prog}, f"Bauprogramm {p['name']}")
        record(f, p, "Terminplan", start, pt + ["Bauprogramm", "Rohbau", "Innenausbau"])
        # RealView-style defects export
        rows = [["Nr", "Ort", "Beschreibung", "BKP", "Unternehmer", "Erfasst", "Frist", "Status", "Erfasst von"]]
        for i, (desc, code) in enumerate(rng.sample(C.DEFECTS, 8), start=1):
            ed = add_days(end, -rng.randint(5, 40))
            done = p["status"] != "aktiv" or rng.random() < 0.4
            rows.append([i, f"{rng.choice(['EG', '1.OG', '2.OG', 'UG'])} {rng.choice(rooms_for(p))}", desc, code,
                         C.FIRMS.get(code, "Diverse"), fmt(ed), fmt(add_days(ed, 30)), "erledigt" if done else "offen", BL])
        f = base / "06_Ausfuehrung" / "Maengel" / "RealView_Export_Maengelliste.xlsx"
        xlsx_file(f, {"Mängel": rows}, f"Mängelliste {p['name']} (RealView-Export, Demo)")
        record(f, p, "Mängelliste", add_days(end, -5), pt + ["Mängelliste", "RealView"] + [r[2].split()[0] for r in rows[1:4]])
        f = base / "06_Ausfuehrung" / "Maengel" / "RealView_Export_Maengelliste.csv"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([C.DEMO_NOTICE])
            w.writerow([project_line()])
            w.writerow(["RealView-Export Mängelliste (Demo)"])
            w.writerows(rows)
        record(f, p, "Mängelliste", add_days(end, -5), pt + ["RealView"] + [r[2].split()[0] for r in rows[1:4]])
        # scanned invoice and delivery note
        inv = add_days(start, 75)
        f = base / "06_Ausfuehrung" / "Rechnungen" / f"Akontorechnung_2_{C.FIRMS['211'].replace(' ', '_')}_Scan.pdf"
        amt = round(p["volume_chf"] * 0.06, -2)
        scan_pdf(f, [[f"{C.FIRMS['211']} (fiktiv)", "Industriestrasse 1, 6430 Schwyz (Demo)", "",
                      "AKONTORECHNUNG Nr. 2", f"Datum: {fmt(inv)}", f"Objekt: {p['name']}, {p['place']}",
                      f"Ihr Zeichen: {BL}", "", "Baumeisterarbeiten gemäss Werkvertrag",
                      f"Akonto 2: CHF {amt:,.2f}".replace(",", "'"), f"MWST 8.1 %: CHF {amt * 0.081:,.2f}".replace(",", "'"),
                      f"Total: CHF {amt * 1.081:,.2f}".replace(",", "'"), "", "Zahlbar innert 30 Tagen netto.",
                      "IBAN CH00 0000 0000 0000 0000 0 (DEMO)"]], stamp=fmt(add_days(inv, 2)))
        record(f, p, "Rechnung", add_days(inv, 2), ["Akontorechnung", "Baumeisterarbeiten", "MWST", C.FIRMS["211"]], ocr=True)
        f = base / "06_Ausfuehrung" / "Lieferscheine" / f"Lieferschein Beton {fmt(add_days(start, 30)).replace('.', '-')}.pdf"
        scan_pdf(f, [["Betonwerk Demo AG – Lieferschein", f"Datum: {fmt(add_days(start, 30))}",
                      f"Baustelle: {p['name']}, {p['place']}", "Sorte: Beton C25/30 XC2 Dmax 32 (Demo)",
                      f"Menge: {rng.randint(6, 9)}.0 m³", "Fahrzeug: SZ 99999 (fiktiv)", "Abladestelle: Bodenplatte",
                      "Unterschrift Empfänger: ____________"]])
        record(f, p, "Lieferschein", add_days(start, 30), ["Lieferschein", "Beton", "Bodenplatte", "C25/30"], ocr=True)
        if p["status"] != "aktiv":
            f = base / "06_Ausfuehrung" / "Abnahmeprotokoll_SIA118.docx"
            docx_file(f, f"Abnahmeprotokoll {p['name']}", [
                f"Datum der Abnahme: {fmt(end)}", f"Teilnehmer: {p['client']}, {BL} (Bauleitung), Unternehmer.",
                "Das Werk wird mit den in der Mängelliste aufgeführten Mängeln abgenommen.",
                "Die Garantiefrist beginnt mit dem Datum der Abnahme. Garantieabnahme nach 2 Jahren.",
            ], table=[["Nr", "Mangel", "Frist"]] + [[str(i), dsc, fmt(add_days(end, 30))] for i, (dsc, _) in enumerate(rng.sample(C.DEFECTS, 4), 1)])
            record(f, p, "Abnahme", end, pt + ["Abnahmeprotokoll", "Garantiefrist", "Garantieabnahme"])

    # 07 Protokolle
    if stage_max >= 7:
        n_meet = 6 if p["status"] == "aktiv" else 4
        last = min(end, status_today)
        for i in range(1, n_meet + 1):
            day = add_days(start, int((last - start).days * i / (n_meet + 1)))
            items, terms = meeting_text(p, i, day)
            parts = ["Teilnehmende: " + ", ".join([L, BL, C.FIRMS["211"], C.FIRMS["214"]]), f"Ort: Baustelle {p['place']}", "## Traktanden"]
            parts += [f"- {it}" for it in items]
            parts += ["## Nächste Sitzung", fmt(add_days(day, 14)) + ", 09:00 Uhr, Baubaracke."]
            name = f"Bausitzung_{i:02d}_{day:%Y-%m-%d}"
            if i % 2:
                f = base / "07_Protokolle" / f"{name}.docx"
                docx_file(f, f"Protokoll Bausitzung Nr. {i} – {p['name']}", parts, author=BL)
            else:
                f = base / "07_Protokolle" / f"{name}.pdf"
                text_pdf(f, f"Protokoll Bausitzung Nr. {i} – {p['name']}", [("Datum", fmt(day)), ("Verfasser", BL)],
                         [("Traktanden", items), ("Nächste Sitzung", fmt(add_days(day, 14)))])
            record(f, p, "Protokoll", day, pt + terms)

    # 08 Fotos
    photo_stages = ["Aushub", "Rohbau", "Holzbau" if "Holzbau" in p["tags"] else "Rohbau", "Fassade", "Innenausbau", "Fertig"]
    if p["phase"] == "Bauprojekt":
        photo_stages = ["Aushub"]  # site visit of the plot only
    elif p["status"] == "aktiv":
        photo_stages = photo_stages[:5]
    last = min(end, status_today)
    for i, stg in enumerate(photo_stages, start=1):
        when = dt.datetime.combine(add_days(start, int((last - start).days * (i - 0.5) / len(photo_stages))), dt.time(9 + i, 12 + i))
        if p["phase"] == "Bauprojekt":
            when = dt.datetime(2026, 5, 12, 11, 5)
        sub = base / "08_Fotos" / f"{when:%Y-%m-%d}_{stg}"
        for k in range(2):
            f = sub / f"IMG_{int(p['number']) * 10 + i * 2 + k:05d}.JPG"
            site_photo(f, p, when + dt.timedelta(minutes=k * 7), stg, i * 10 + k, gps=not (i == 2 and k == 1))
            record(f, p, "Foto", when.date(), [ascii_de(p["name"]), stg], edge=None if not (i == 2 and k == 1) else "no_gps")

    # 09 Plaene
    f = base / "09_Plaene" / f"{p['number']}_Grundriss_EG_1-100.pdf"
    rooms = plan_rooms(p)
    plan_pdf(f, p, "Grundriss Erdgeschoss", rooms)
    record(f, p, "Plan", d3 if stage_max >= 3 else d2, [p["name"], "Grundriss", "Erdgeschoss"] + [r[0] for r in rooms[:3]])
    f = base / "09_Plaene" / f"{p['number']}_Grundriss_EG_1-100.dxf"
    dxf_file(f, p, "Grundriss Erdgeschoss", rooms)
    record(f, p, "Plan", d3 if stage_max >= 3 else d2, [p["name"], "Grundriss Erdgeschoss", "Massstab 1:100"] + [r[0] for r in rooms[:2]])
    f = base / "09_Plaene" / "IFC" / f"{p['number']}_{p['slug']}_ARCH.ifc"
    ifc_file(f, p, storeys=4 if (p["units"] or 0) > 6 else 2, rooms=rooms_for(p))
    record(f, p, "IFC", d3 if stage_max >= 3 else d2, [p["name"], "IfcSpace", "EI 30"] + rooms_for(p)[:2])
    for ext, what in ((".pln", "ArchiCAD-Projektdatei"), (".dwg", "DWG-Austauschdatei")):
        f = base / "09_Plaene" / f"{p['number']}_{p['slug']}{ext}"
        f.write_bytes(f"DEMODATEN Platzhalter für {what}. Kein echtes CAD-Modell.\n".encode())
        record(f, p, "CAD", d3 if stage_max >= 3 else d2, [], edge="name_only")
    # PNG export of the plan, as a screenshot
    f = base / "09_Plaene" / "Visualisierung_Strassenansicht.png"
    f.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1200, 800), (236, 236, 232))
    dr = ImageDraw.Draw(img)
    dr.rectangle((250, 260, 950, 680), fill=(214, 208, 196), outline=(60, 60, 60), width=3)
    for wx in range(290, 920, 110):
        for wy in (300, 420, 540):
            dr.rectangle((wx, wy, wx + 60, wy + 80), fill=(80, 95, 110))
    dr.polygon([(230, 260), (600, 120), (970, 260)], fill=(120, 80, 60))
    dr.text((30, 740), f"DEMODATEN · Visualisierung {p['name']}", fill=(176, 0, 32), font=font(28))
    img.save(f, "PNG")
    record(f, p, "Visualisierung", d2, [])  # text only in pixels
    CURRENT = None


# ---------------------------------------------------------------- office, norms, edge cases


def build_office() -> None:
    o = SHARE / "_Office"
    day = dt.date(2026, 1, 15)
    # HR: restricted to buero-leitung
    f = o / "Personal" / "Lohnliste_2026_DEMO.xlsx"
    rows = [["Name", "Funktion", "Pensum %", "Jahreslohn CHF (fiktiv)"]]
    for name, role, *_ in C.USERS[:14]:
        rows.append([name, role, rng.choice([60, 80, 90, 100]), rng.randrange(18_000 if "Lernend" in role else 72_000,
                                                                                 24_000 if "Lernend" in role else 140_000, 500)])
    xlsx_file(f, {"Löhne": rows}, "Lohnliste 2026 (fiktiv)")
    record(f, None, "Personal", day, ["Lohnliste", "Jahreslohn", "Pensum"], restricted=["buero-leitung"])
    f = o / "Personal" / "Mitarbeitende" / "Arbeitsvertrag_Muster_Bauleitung.docx"
    docx_file(f, "Arbeitsvertrag (Muster, fiktiv)", [f"Arbeitgeberin: {C.OFFICE}", "Funktion: Bauleiter:in",
                                                     "Probezeit 3 Monate, Kündigungsfrist 3 Monate (fiktiv).", "Ferien: 25 Tage."])
    record(f, None, "Personal", day, ["Arbeitsvertrag", "Probezeit", "Kündigungsfrist"], restricted=["buero-leitung"])
    f = o / "Personal" / "Qualifikation_Lernende_2026.pdf"
    text_pdf(f, "Qualifikationsgespräch Lernende (fiktiv)", [("Jahr", "2026")], [
        ("Bewertung", "Fachkompetenz gut, Planlesen sehr gut, Berufsschule Noten im Durchschnitt 5.0 (fiktiv)."),
        ("Ziele", "Selbständiges Zeichnen von Werkplänen in ArchiCAD."),
    ])
    record(f, None, "Personal", day, ["Qualifikationsgespräch", "Lernende", "Berufsschule"], restricted=["buero-leitung"])
    # Finance: restricted to buero-leitung + administration
    f = o / "Finanzen" / "Honorarcontrolling_2026.xlsx"
    rows = [["Projekt", "Honorar CHF", "Aufwand bisher CHF", "Stand %"]]
    for p in C.PROJECTS:
        fee = round(p["volume_chf"] * 0.13, -2)
        rows.append([f"{p['number']} {p['name']}", fee, round(fee * rng.uniform(0.3, 1.1), -2), rng.randint(20, 100)])
    xlsx_file(f, {"Controlling": rows}, "Honorarcontrolling 2026 (fiktiv)")
    record(f, None, "Finanzen", day, ["Honorarcontrolling", "Aufwand"], restricted=["buero-leitung", "administration"])
    # Templates and admin: open to all staff
    f = o / "Vorlagen" / "Vorlage_Protokoll_Bausitzung.docx"
    docx_file(f, "Vorlage Protokoll Bausitzung", ["Projekt:", "Datum:", "Teilnehmende:", "## Traktanden", "- Termine", "- Kosten", "- Qualität", "- Sicherheit"])
    record(f, None, "Vorlage", dt.date(2023, 3, 1), ["Vorlage", "Bausitzung", "Traktanden"])
    f = o / "Vorlagen" / "Checkliste_Baueingabe_Kanton_SZ.docx"
    docx_file(f, "Checkliste Baueingabe Kanton Schwyz (fiktiv)", [
        "- Baugesuchsformular unterschrieben", "- Situationsplan 1:500 mit Grenzabständen", "- Grundrisse, Schnitte, Fassaden 1:100",
        "- Energienachweis", "- Brandschutznachweis nach VKF", "- Kanalisationsplan", "- Parkplatznachweis"])
    record(f, None, "Checkliste", dt.date(2024, 6, 1), ["Checkliste", "Baueingabe", "Grenzabstände", "Kanalisationsplan"])
    f = o / "Administration" / "Ferienplan 2026.xlsx"
    xlsx_file(f, {"Ferien": [["Name", "Von", "Bis"]] + [[n, "13.07.2026", "31.07.2026"] for n, *_ in C.USERS[:6]]}, "Ferienplan 2026")
    record(f, None, "Administration", dt.date(2026, 1, 8), ["Ferienplan"])
    f = o / "Administration" / "Telefonliste.pdf"
    text_pdf(f, "Telefonliste (fiktiv)", [], [("Mitarbeitende", {"table": [["Name", "Funktion", "Intern"]] +
                                                                    [[n, r, str(200 + i)] for i, (n, r, *_) in enumerate(C.USERS[:14])]})])
    record(f, None, "Administration", dt.date(2026, 2, 1), ["Telefonliste"] + [C.USERS[0][0]])


def build_norms() -> None:
    nd = SHARE / "Normen"
    for n in C.TEST_NORMS:
        editions = [n["edition"]] + ([n["previous"]] if n["previous"] else [])
        for ed in editions:
            sections = list(n["sections"])
            if ed != n["edition"]:
                sections = [(h, b.replace("0.7 mm", "0.65 mm")) for h, b in sections if not h.startswith("6 ")]
            f = nd / "TEST-Normen" / f"{n['code'].replace(' ', '_')}_{ed}.pdf"
            # each section on its own page so page citations can be tested
            text_pdf(f, f"{n['code']}:{ed} {n['title']}", [
                ("Herausgeber", "Dossra Demo (fiktiv, keine SIA-Norm)"), ("Ausgabe", ed),
                ("Status", "gültig" if ed == n["edition"] else "ersetzt"),
            ], [(h, [b] + ["Erläuterung (fiktiv): " + b] * 6) for h, b in sections]
               + ([("Änderungen", n["changes"])] if n["changes"] and ed == n["edition"] else []),
               page_per_section=True)
            record(f, None, "Norm", dt.date(int(ed), 1, 1), [n["code"], ed] + n["keywords"],
                   norm={"code": n["code"], "edition": ed, "fictional": True})
    f = nd / "LIESMICH.txt"
    f.write_text("DEMODATEN\n\nTEST-Normen sind frei erfundene Demonormen zum Testen von Suche, Zitaten "
                 "(Dokument, Seite, Ausgabe) und Änderungsmeldungen. Sie sind keine SIA-Normen und enthalten "
                 "keinen SIA-Text. Echte SIA-Normen erscheinen in Dossra nur als Registereintrag "
                 "(Nummer, Ausgabe, Titel, Link), siehe norm-register.csv.\n", encoding="utf-8")
    record(f, None, "Hinweis", dt.date(2026, 12, 21), ["TEST-Normen", "Demonormen"])


def build_edge_cases() -> None:
    e = SHARE / "Projekte" / "_Diverses"
    day = dt.date(2025, 5, 5)
    # NFD-normalised umlaut file name (as macOS often writes to SMB)
    nfd = unicodedata.normalize("NFD", "Notiz Bürogebäude Gestaltungsplan Säntis.docx")
    f = e / nfd
    docx_file(f, "Notiz Gestaltungsplan (fiktiv)", ["Dateiname in NFD-Unicode, um macOS-Umlaute zu testen.",
                                                    "Stichwort: Gestaltungsplan, Ausnützungsziffer 0.8 (fiktiv)."])
    record(f, None, "Notiz", day, ["Gestaltungsplan", "Ausnützungsziffer"], edge="nfd_filename")
    f = e / "Passwortgeschuetzt_Offerte.pdf"
    text_pdf(f, "Passwortgeschützte Offerte (fiktiv)", [], [("Inhalt", "Dieses PDF ist verschlüsselt. Passwort: demo")], encrypt="demo")
    record(f, None, "Offerte", day, [], edge="encrypted_pdf")
    f = e / "Defekt_abgebrochener_Upload.pdf"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"%PDF-1.4\n%DEMODATEN defekt\n1 0 obj\n<< /Type /Catalog")
    record(f, None, "Defekt", day, [], edge="corrupt_file")
    f = e / "Kopie von Bauprogramm.xlsx"
    src = next(SHARE.glob("Projekte/2503_*/06_Ausfuehrung/Bauprogramm.xlsx"))
    shutil.copy2(src, f)
    record(f, None, "Terminplan", day, ["Bauprogramm"], edge="duplicate")
    f = e / "leer.txt"
    f.write_text("", encoding="utf-8")
    record(f, None, "Leer", day, [], edge="empty_file")
    f = e / ".DS_Store"
    f.write_bytes(b"\x00\x00\x00\x01Bud1DEMO")
    record(f, None, "System", day, [], edge="system_file_ignore")
    f = e / "~$Bauprogramm.xlsx"
    f.write_bytes(b"DEMO lock file")
    record(f, None, "System", day, [], edge="office_lock_file_ignore")
    deep = e / "Sehr" / "tief" / "verschachtelter" / "Ordner" / "mit einem ziemlich langen Namen für Pfadtests"
    f = deep / "Notiz Pfadlänge.docx"
    docx_file(f, "Notiz Pfadlänge", ["Testet lange Pfade auf dem NAS."])
    record(f, None, "Notiz", day, ["Pfadlänge"], edge="deep_path")


# ---------------------------------------------------------------- seed, register, manifest


# ---------------------------------------------------------------- Grundstücke (parcel register, Idee 16)

DEMO_STREETS = ["Seestrasse", "Hauptstrasse", "Dorfstrasse", "Bahnhofstrasse", "Kirchweg", "Schulweg", "Mattenweg",
                "Gartenstrasse", "Sonnenrain", "Bergstrasse", "Feldweg", "Rosenweg", "Bachstrasse", "Lindenstrasse"]
DEMO_PLACES = [("Oberägeri", "ZG", 1706, 47.1364, 8.6178), ("Unterägeri", "ZG", 1709, 47.1373, 8.5858),
               ("Ingenbohl", "SZ", 1367, 46.9962, 8.6074), ("Schwyz", "SZ", 1372, 47.0207, 8.6541),
               ("Steinen", "SZ", 1373, 47.0497, 8.6116), ("Arth", "SZ", 1362, 47.0557, 8.5327),
               ("Gersau", "SZ", 1311, 46.9934, 8.5249), ("Muotathal", "SZ", 1371, 46.975, 8.78)]
DEMO_ZONES = [("W2", "Wohnzone 2 · AZ 0.45"), ("W3", "Wohnzone 3 · AZ 0.60"), ("WG3", "Wohn- und Gewerbezone 3 · AZ 0.70"),
              ("K", "Kernzone"), ("OeB", "Zone für öffentliche Bauten")]


def lv95(lat: float, lon: float) -> tuple[float, float]:
    p, lam = (lat * 3600 - 169028.66) / 10000, (lon * 3600 - 26782.5) / 10000
    e = 2600072.37 + 211455.93 * lam - 10938.51 * lam * p - 0.36 * lam * p**2 - 44.54 * lam**3
    n = 1200147.07 + 308807.95 * p + 3745.25 * lam**2 + 76.63 * p**2 - 194.56 * lam**2 * p + 119.79 * p**3
    return round(e, 1), round(n, 1)


def demo_parcels(projects: list[dict]) -> list[dict]:
    """Invented parcels in real municipalities: numbers, E-GRIDs (CH9...), EGIDs (9...) and figures are made up.
    One parcel per project (the project gets its E-GRID), plus neighbours to filter. Never owner data."""
    r = random.Random(16)
    out: list[dict] = []
    places = {name: (kt, bfs, lat, lon) for name, kt, bfs, lat, lon in DEMO_PLACES}

    def parcel(place: str, address: str, zone: tuple[str, str], year: int, lat: float | None = None,
               lon: float | None = None) -> dict:
        kt, bfs, plat, plon = places[place]
        i = len(out) + 1
        e, n = lv95(lat if lat is not None else plat + r.uniform(-0.004, 0.004),
                    lon if lon is not None else plon + r.uniform(-0.006, 0.006))
        buildings = [{"egid": 900000000 + i * 10, "address": address, "year": year, "dwellings": r.choice([1, 1, 2, 4, 6, 8, 12]),
                      "category": "Gebäude mit Wohnnutzung", "heating": r.choice(["Wärmepumpe", "Heizöl", "Gas", "Holz", "Fernwärme"])}]
        if r.random() < 0.25:
            buildings.append({"egid": 900000000 + i * 10 + 1, "address": address, "year": year + r.randint(5, 40),
                              "dwellings": 0, "category": "Nebengebäude", "heating": None})
        item = {"egrid": f"CH9{bfs:04d}{i:07d}", "canton": kt, "municipality": place, "bfs_nr": bfs,
                "number": str(r.randint(300, 4800)), "address": address, "area_m2": r.choice(range(420, 2600, 7)),
                "zone": zone[0], "zone_text": zone[1], "noise_level": "ES III" if zone[0] in ("WG3", "K") else "ES II",
                "oereb_note": r.choice(["keine weitere Einschränkung", "keine weitere Einschränkung", "Gewässerraum",
                                        "Gefahrenzone gering (blau)", "Ortsbildschutz (ISOS)"]),
                "e": e, "n": n, "source": "Demodaten (erfunden)", "buildings": buildings}
        out.append(item)
        return item

    for p in C.PROJECTS:
        if p["municipality"] not in places:
            continue
        it = parcel(p["municipality"], p["address"], r.choice(DEMO_ZONES[:3]), r.randint(1950, 2015), p["lat"], p["lon"])
        for proj in projects:
            if proj["number"] == p["number"]:
                proj["egrid"] = it["egrid"]
    for place in places:
        for _ in range(r.randint(4, 8)):
            parcel(place, f"{r.choice(DEMO_STREETS)} {r.randint(1, 60)}", r.choice(DEMO_ZONES), r.randint(1890, 2023))
    return out


def write_seed() -> None:
    projects = []
    for p in C.PROJECTS:
        projects.append({
            "number": p["number"], "name": p["name"], "phase": p["phase"], "status": p["status"],
            "address": f"{p['address']}, {p['zip']} {p['place']}", "municipality": p["municipality"],
            "canton": p["canton"], "tags": p["tags"],
            "folders": [f"Projekte/{p['number']}_{p['slug']}"], "norms": p["norms"],
            "client": p["client"], "partners": p["partners"], "start": p["start"], "end": p["end"],
            "lat": p["lat"], "lon": p["lon"],
        })
    users = []
    for name, role, sysrole, groups in C.USERS:
        local = (unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
                 .replace(" (demo)", "").replace(" ", "."))
        users.append({
            "email": f"{local}@{C.MAIL_DOMAIN}", "name": name, "title": role, "role": sysrole,
            "nas_groups": groups,
            "projects": {nr: rl for nr, roles in C.PROJECT_ROLES.items() for n, rl in roles.items() if n == name},
        })
    seed = {
        "_comment": C.DEMO_NOTICE + " Folder paths are relative to the Dossra-Demo share root.",
        "projects": projects,
        "parcels": demo_parcels(projects),
        "users": users,
        "access_rules": [
            {"path": "_Office/Personal", "groups": ["buero-leitung"]},
            {"path": "_Office/Finanzen", "groups": ["buero-leitung", "administration"]},
            {"path": "Projekte", "groups": ["projekte", "lernende"]},
            {"path": next(f"Projekte/{p['number']}_{p['slug']}" for p in C.PROJECTS if p["number"] == "2402"), "groups": ["projekte", "lernende", "extern-partner"]},
            {"path": "_Office", "groups": ["projekte", "lernende"]},
            {"path": "Normen", "groups": ["projekte", "lernende", "extern-partner"]},
        ],
    }
    (OUT / "seed.json").write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")


def write_register() -> None:
    """norm-register.csv for `dossra seed-norms`: register rows for every Grundlagen pack (no norm text). Laws link
    to their free full text; the office's own rule and a contract point to files in the demo share. The fictional
    TEST norms and the office rule have "Volltext im Index" on: their text comes from the demo share."""
    fed = "https://www.fedlex.admin.ch/eli/cc/"
    with (OUT / "norm-register.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "edition", "title", "publisher", "status", "viewer_url", "topics", "keywords", "pack",
                    "full_text_url", "file_path", "deadline", "text_indexed"])
        for code, ed, title, pub, topics in C.REGISTER:
            url = "https://www.bsvonline.ch/" if pub == "VKF" else ""
            w.writerow([code, ed, title, pub, "ungeprüft", url, ";".join(topics), "", "bau_ch", url, "", "", ""])
        for n in C.TEST_NORMS:
            w.writerow([n["code"], n["edition"], n["title"], "Dossra Demo (fiktiv)", "gültig",
                        f"Normen/TEST-Normen/{n['code'].replace(' ', '_')}_{n['edition']}.pdf",
                        ";".join(n["topics"]), ";".join(n["keywords"]), "bau_ch", "",
                        f"Normen/TEST-Normen/{n['code'].replace(' ', '_')}_{n['edition']}.pdf", "", "ja"])
            if n["previous"]:
                w.writerow([n["code"], n["previous"], n["title"], "Dossra Demo (fiktiv)", "ersetzt",
                            f"Normen/TEST-Normen/{n['code'].replace(' ', '_')}_{n['previous']}.pdf",
                            ";".join(n["topics"]), ";".join(n["keywords"]), "bau_ch", "",
                            f"Normen/TEST-Normen/{n['code'].replace(' ', '_')}_{n['previous']}.pdf", "", ""])
        laws = [
            ("SR 235.1", "01.09.2023", "Bundesgesetz über den Datenschutz (DSG)", "Fedlex", "recht_ch", fed + "2022/491/de"),
            ("SR 220", "1911", "Obligationenrecht (OR)", "Fedlex", "recht_ch", fed + "27/317_321_377/de"),
            ("SN EN 1995-1-1", "2004+A2", "Eurocode 5: Holzbau", "SNV", "technik", ""),
            ("ISO 19650-2", "2018", "BIM: Informationsmanagement", "ISO", "technik", ""),
            ("EU 2016/679", "2016", "Datenschutz-Grundverordnung (DSGVO)", "EU", "eu_recht",
             "https://eur-lex.europa.eu/eli/reg/2016/679/oj"),
        ]
        for code, ed, title, pub, pack, url in laws:
            w.writerow([code, ed, title, pub, "ungeprüft", "", "", "", pack, url, "", "", ""])
        # The office's own rule and one contract with a deadline (files from build_office and the projects).
        w.writerow(["MA-03", "Version 2", "Checkliste Baueingabe Kanton Schwyz (intern)", "Büro", "gültig", "",
                    "Baueingabe", "Checkliste", "eigene", "", "_Office/Vorlagen/Checkliste_Baueingabe_Kanton_SZ.docx", "", "ja"])
        contract = next(iter(sorted(SHARE.glob("Projekte/*/05_Ausschreibung/Werkvertrag *.docx"))), None)
        if contract is not None:
            number = contract.relative_to(SHARE).parts[1].split("_")[0]
            w.writerow([f"V-{number}-01", "Rügefrist", contract.stem, "Büro", "gültig", "", "Werkvertrag", "Rügefrist",
                        "vertraege", "", contract.relative_to(SHARE).as_posix(), "2027-03-29", ""])


def write_readme() -> None:
    text = f"""DEMODATEN – Demo-Ablage für Dossra

{C.DEMO_NOTICE}

Das Büro {C.OFFICE}, alle Projekte, Bauherrschaften, Personen, Firmen,
Dokumente, Zahlen, Fotos und Pläne sind erfunden. Nur die Gemeinden sind echt.

Ordner:
  Projekte/<Nr>_<Name>/01_Akquise … 09_Plaene
  Projekte/_Diverses     Sonderfälle (Umlaute NFD, Passwort-PDF, defekte Datei, Duplikat …)
  _Office/Personal       nur Gruppe buero-leitung
  _Office/Finanzen       nur buero-leitung und administration
  Normen/TEST-Normen     erfundene Demonormen (keine SIA-Normen)
"""
    (SHARE / "LIESMICH_DEMODATEN.txt").write_text(text, encoding="utf-8")
    record(SHARE / "LIESMICH_DEMODATEN.txt", None, "Hinweis", dt.date(2026, 12, 21), ["DEMODATEN"])


def make_zip() -> Path:
    z = OUT / f"{ROOT_NAME}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(SHARE.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo.from_file(path, f"{ROOT_NAME}/{path.relative_to(SHARE).as_posix()}")
                with path.open("rb") as fh:
                    zf.writestr(info, fh.read(), zipfile.ZIP_DEFLATED)
        for name in ("seed.json", "norm-register.csv", "manifest.json"):
            zf.write(OUT / name, f"_dossra/{name}")
    return z


# ---------------------------------------------------------------- expected terms check


def file_text(path: Path) -> tuple[str, str]:
    """Return (text a search index can get from the file, where it comes from)."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            if path in SCAN_TEXT:
                return SCAN_TEXT[path], "ocr"
            r = PdfReader(str(path))
            if r.is_encrypted:
                return "", "none"
            return "\n".join(pg.extract_text() or "" for pg in r.pages), "text_layer"
        if ext == ".docx":
            doc = Document(str(path))
            parts = [p.text for p in doc.paragraphs]
            parts += [c.text for t in doc.tables for row in t.rows for c in row.cells]
            for s in doc.sections:
                parts += [p.text for p in s.header.paragraphs + s.footer.paragraphs]
            return "\n".join(parts), "text_layer"
        if ext == ".xlsx":
            wb = load_workbook(str(path), read_only=True)
            return "\n".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None), "text_layer"
        if ext == ".pptx":
            prs = Presentation(str(path))
            return "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame), "text_layer"
        if ext in (".csv", ".txt"):
            return path.read_text(encoding="utf-8"), "text_layer"
        if ext == ".ifc":
            raw = path.read_text(encoding="ascii")
            return re.sub(r"\\X2\\([0-9A-F]{4})\\X0\\", lambda m: chr(int(m.group(1), 16)), raw), "text_layer"
        if ext == ".dxf":
            import ezdxf

            msp = ezdxf.readfile(str(path)).modelspace()
            return "\n".join(e.dxf.text for e in msp.query("TEXT")), "text_layer"
        if ext in (".jpg", ".jpeg"):
            ex = Image.open(path).getexif()
            return " ".join(str(ex.get(t, "")) for t in (0x010E, 0x013B, 0x8298)), "exif"
    except Exception:  # corrupt or unreadable files have no text
        return "", "none"
    return "", "none"


def norm_text(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold()


def check_terms() -> int:
    """Keep only expected terms that really occur in each file's extractable text."""
    dropped = 0
    for m in MANIFEST:
        text, source = file_text(SHARE / m["path"])
        hay = norm_text(text)
        keep = [t for t in m["expected_terms"] if norm_text(t) in hay]
        dropped += len(m["expected_terms"]) - len(keep)
        m["expected_terms"] = keep
        m["text_source"] = source
    return dropped


def main() -> None:
    global OUT, SHARE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(HERE / "out"), help="output folder (default demo-data/out)")
    ap.add_argument("--zip", action="store_true", help="also write Dossra-Demo.zip")
    a = ap.parse_args()
    OUT = Path(a.out)
    SHARE = OUT / ROOT_NAME
    if SHARE.exists():
        shutil.rmtree(SHARE)
    SHARE.mkdir(parents=True)
    for p in C.PROJECTS:
        build_project(p)
    build_office()
    build_norms()
    build_edge_cases()
    write_readme()
    write_seed()
    write_register()
    MANIFEST.sort(key=lambda m: m["path"])
    dropped = check_terms()
    print(f"expected_terms checked against file text, {dropped} terms not found and removed")
    (OUT / "manifest.json").write_text(json.dumps({"_comment": C.DEMO_NOTICE, "root": ROOT_NAME, "files": MANIFEST},
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    size = sum(f.stat().st_size for f in SHARE.rglob("*") if f.is_file())
    print(f"{len(MANIFEST)} files, {size / 1e6:.1f} MB in {SHARE}")
    if a.zip:
        print(f"zip: {make_zip()}")


if __name__ == "__main__":
    main()
