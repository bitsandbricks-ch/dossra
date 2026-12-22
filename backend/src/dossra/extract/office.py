"""Word, Excel and PowerPoint (the zip-based formats since Office 2007).

Word is read straight from its XML, so text in text boxes, content controls, nested tables, headers, footers,
footnotes and comments is found too. Pages follow the page breaks Word stored when the file was last saved; a file
without them is one page "Dokument".
"""

from __future__ import annotations

import datetime as dt
import io
import re
import xml.etree.ElementTree as ET  # noqa: S405 - parses Office XML from the NAS; no DTDs or entities are expanded
import zipfile

from .base import Extracted, ExtractError, Page, clean, is_encrypted_office, open_zip
from .meta import office_meta
from .pdf import clean_title

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DC = "{http://purl.org/dc/elements/1.1/}"


def _check_encrypted(data: bytes, kind: str) -> None:
    if is_encrypted_office(data):
        raise ExtractError(f"{kind} ist passwortgeschützt: nur Name und Ordner durchsuchbar")


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        raw = z.read(name)
    except KeyError:
        return None
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw[:2000]:
        return None  # Office never writes these; refuse instead of expanding entities
    try:
        return ET.fromstring(raw)  # noqa: S314 - see the DOCTYPE check above
    except ET.ParseError:
        return None


def _props(z: zipfile.ZipFile) -> dict:
    """Author, last editor, revision, creation day and program from docProps."""
    return office_meta(_xml(z, "docProps/core.xml"), _xml(z, "docProps/app.xml"))


def _core_title(z: zipfile.ZipFile) -> str | None:
    root = _xml(z, "docProps/core.xml")
    el = root.find(f"{DC}title") if root is not None else None
    return clean_title(el.text) if el is not None else None


# --- Word ---------------------------------------------------------------------------------------------------------

MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


class _WordText:
    """Walks one Word XML part and collects lines, split into pages at page breaks.

    Table rows become one line "cell | cell". Text boxes are stored twice by Word (modern and VML fallback); the
    fallback is skipped. Paragraphs inside a text box are added after the paragraph that anchors the box."""

    def __init__(self, split_pages: bool) -> None:
        self.split_pages = split_pages
        self.pages: list[list[str]] = [[]]

    def walk(self, el: ET.Element) -> None:
        for child in el:
            if child.tag == MC_FALLBACK:
                continue
            if child.tag == f"{W}p":
                self._paragraph(child)
            elif child.tag == f"{W}tr":
                cells = [self._flat(tc) for tc in child.findall(f"{W}tc")]
                self.pages[-1].append(" | ".join(dict.fromkeys(c for c in cells if c)))
            else:
                self.walk(child)

    def _paragraph(self, p: ET.Element) -> None:
        buf: list[str] = []
        boxes: list[ET.Element] = []
        self._runs(p, buf, boxes)
        self.pages[-1].append("".join(buf))
        for box in boxes:
            self.walk(box)

    def _runs(self, el: ET.Element, buf: list[str], boxes: list[ET.Element]) -> None:
        for child in el:
            tag = child.tag
            if tag == MC_FALLBACK:
                continue
            if tag == f"{W}txbxContent":
                boxes.append(child)
            elif tag == f"{W}t" and child.text:
                buf.append(child.text)
            elif tag == f"{W}tab":
                buf.append("\t")
            elif tag in (f"{W}br", f"{W}cr"):
                if self.split_pages and child.get(f"{W}type") == "page":
                    self._new_page(buf)
                else:
                    buf.append("\n")
            elif tag == f"{W}lastRenderedPageBreak" and self.split_pages:
                self._new_page(buf)
            else:
                self._runs(child, buf, boxes)

    def _new_page(self, buf: list[str]) -> None:
        if not buf and not any(x.strip() for x in self.pages[-1]):
            return  # break at the very top of a page
        self.pages[-1].append("".join(buf))
        buf.clear()
        self.pages.append([])

    def _flat(self, el: ET.Element) -> str:
        """All text of a table cell on one line (nested tables included)."""
        parts: list[str] = []

        def rec(e: ET.Element) -> None:
            for c in e:
                if c.tag == MC_FALLBACK:
                    continue
                if c.tag == f"{W}t" and c.text:
                    parts.append(c.text)
                else:
                    rec(c)
                    if c.tag == f"{W}p":
                        parts.append(" ")

        rec(el)
        return " ".join("".join(parts).split())


def extract_docx(data: bytes) -> Extracted:
    _check_encrypted(data, "Word-Datei")
    z = open_zip(data, "Word-Datei")
    body = _xml(z, "word/document.xml")
    if body is None:
        raise ExtractError("Word-Datei nicht lesbar: Inhalt fehlt oder ist beschädigt")
    w = _WordText(split_pages=True)
    w.walk(body)
    extra = _WordText(split_pages=False)
    for name in sorted(z.namelist()):
        if name.startswith(("word/header", "word/footer")) or name in ("word/footnotes.xml", "word/endnotes.xml",
                                                                         "word/comments.xml"):
            root = _xml(z, name)
            if root is not None:
                extra.walk(root)
    texts = [clean("\n".join(lines)) for lines in w.pages]
    while len(texts) > 1 and not texts[-1]:
        texts.pop()
    extra_text = clean("\n".join(_dedupe(extra.pages[0])))
    out = Extracted(title=_core_title(z), meta=_props(z))
    comments = _xml(z, "word/comments.xml")
    n_comments = len(comments.findall(f"{W}comment")) if comments is not None else 0
    if n_comments:
        out.meta["comments"] = n_comments
    if body.find(f".//{W}ins") is not None or body.find(f".//{W}del") is not None:
        out.meta["tracked_changes"] = True
    if len(texts) == 1:
        out.pages = [Page("Dokument", clean(texts[0] + "\n" + extra_text))]
    else:
        out.pages = [Page(f"S. {i}", t) for i, t in enumerate(texts, 1)]
        if extra_text:
            out.pages.append(Page("Kopf-/Fusszeilen, Fussnoten, Kommentare", extra_text))
    return out


def _dedupe(lines: list[str]) -> list[str]:
    """Drop repeated non-empty lines (headers repeat per section, text boxes appear in two XML variants)."""
    seen: set[str] = set()
    out = []
    for line in lines:
        key = line.strip()
        if key and key in seen:
            continue
        seen.add(key)
        out.append(line)
    return out


# --- Excel --------------------------------------------------------------------------------------------------------

def _cell(v: object) -> str:
    """Cell values as people would search them: 1250.0 -> 1250, dates as 31.12.2026."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, dt.datetime):
        return v.strftime("%d.%m.%Y") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, dt.date):
        return v.strftime("%d.%m.%Y")
    return str(v).strip()


_FORMULA = re.compile(rb"<f[ >]")


def extract_xlsx(data: bytes, max_chars: int) -> Extracted:
    import openpyxl

    _check_encrypted(data, "Excel-Datei")
    open_zip(data, "Excel-Datei")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"Excel-Datei nicht lesbar: Datei ist beschädigt ({type(exc).__name__})") from exc
    z = open_zip(data, "Excel-Datei")
    out = Extracted(title=clean_title(wb.properties.title), meta=_props(z))
    out.meta["sheets"] = [ws.title for ws in wb.worksheets][:50]
    links = sum(1 for n in z.namelist() if n.startswith("xl/externalLinks/externalLink"))
    if links:
        out.meta["external_links"] = links
    formulas = sum(len(_FORMULA.findall(z.read(n))) for n in z.namelist() if n.startswith("xl/worksheets/sheet"))
    if formulas:
        out.meta["formulas"] = formulas
    total = 0
    rows = 0
    try:
        for ws in wb.worksheets:
            lines: list[str] = []
            for row in ws.iter_rows(values_only=True):
                vals = [_cell(v) for v in row if v is not None and str(v).strip()]
                if vals:
                    rows += 1
                    line = " | ".join(vals)
                    lines.append(line)
                    total += len(line)
                    if total > max_chars:
                        break
            out.pages.append(Page(f"Blatt {ws.title}", clean("\n".join(lines))))
            if total > max_chars:
                out.note = "Sehr grosse Tabelle: nur der Anfang ist durchsuchbar"
                break
    except Exception as exc:  # noqa: BLE001 - a broken sheet in the middle of the file
        if not out.pages:
            raise ExtractError(f"Excel-Datei nicht lesbar: Datei ist beschädigt ({type(exc).__name__})") from exc
        out.note = "Excel-Datei teilweise beschädigt: nur die ersten Blätter sind durchsuchbar"
    finally:
        wb.close()
    out.meta["rows"] = rows
    return out


# --- PowerPoint ---------------------------------------------------------------------------------------------------

def _shape_texts(shapes) -> list[str]:  # noqa: ANN001 - python-pptx shape collection
    parts: list[str] = []
    for shape in shapes:
        if shape.shape_type == 6:  # MSO_SHAPE_TYPE.GROUP: text inside grouped shapes
            parts += _shape_texts(shape.shapes)
            continue
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            parts.append(shape.text_frame.text)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
    return parts


def extract_pptx(data: bytes) -> Extracted:
    from pptx import Presentation

    _check_encrypted(data, "PowerPoint-Datei")
    open_zip(data, "PowerPoint-Datei")
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"PowerPoint-Datei nicht lesbar: Datei ist beschädigt ({type(exc).__name__})") from exc
    z = open_zip(data, "PowerPoint-Datei")
    out = Extracted(title=clean_title(prs.core_properties.title), meta=_props(z))
    titles: list[str] = []
    notes = 0
    for i, slide in enumerate(prs.slides, 1):
        parts = _shape_texts(slide.shapes)
        title = slide.shapes.title.text_frame.text.strip() if slide.shapes.title is not None else ""
        if title:
            titles.append(clean(title).replace("\n", " "))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            if slide.notes_slide.notes_text_frame.text.strip():
                notes += 1
            parts.append(slide.notes_slide.notes_text_frame.text)
        out.pages.append(Page(f"Folie {i}", clean("\n".join(parts))))
    out.meta["slides"] = len(out.pages)
    if notes:
        out.meta["notes"] = notes
    if titles:
        out.meta["slide_titles"] = titles[:30]
    return out
