"""Text from the files on the NAS: PDF (with OCR for scans), Word, Excel, PowerPoint, plain text, images (OCR) and
IFC models (names of project, site, building, storeys and spaces). Other files (ArchiCAD .pln, DWG, old .doc) are
found by name and path only.

Each result is a list of pages so that hits can be cited as "S. 4", "Folie 3" or "Blatt Kosten".
"""

from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("dossra.extract")

TEXT_EXT = {"txt", "md", "csv", "tsv", "log", "xml", "json", "html", "htm"}
IMAGE_EXT = {"jpg", "jpeg", "png", "tif", "tiff"}
SUPPORTED = {"pdf", "docx", "docm", "xlsx", "xlsm", "pptx", "ifc"} | TEXT_EXT | IMAGE_EXT
NAME_ONLY = {"pln", "pla", "dwg", "dxf", "doc", "xls", "ppt", "skp", "3dm", "rvt", "msg", "eml", "zip"}

# A PDF page with fewer characters than this is treated as a scan.
MIN_CHARS_PER_PAGE = 25


@dataclass
class Page:
    label: str
    text: str


@dataclass
class Extracted:
    pages: list[Page] = field(default_factory=list)
    title: str | None = None
    ocr_used: bool = False
    note: str | None = None

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


class ExtractError(Exception):
    pass


def _clean(t: str) -> str:
    t = t.replace("\x00", "").replace("\u00ad", "")
    t = re.sub(r"-\n(?=[a-zäöü])", "", t)  # words hyphenated at line ends
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _pdf(data: bytes, path: str | None, *, ocr: bool, languages: str, max_chars: int) -> Extracted:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - broken PDFs are common on a NAS
        raise ExtractError(f"PDF nicht lesbar: {type(exc).__name__}") from exc
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise ExtractError("PDF ist verschlüsselt") from exc
    out = Extracted()
    meta = reader.metadata
    if meta and meta.title and str(meta.title).strip():
        out.title = str(meta.title).strip()[:500]
    total = 0
    scanned = 0
    for i, page in enumerate(reader.pages, 1):
        try:
            t = _clean(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one bad page must not lose the rest
            t = ""
        if len(t) < MIN_CHARS_PER_PAGE:
            scanned += 1
        total += len(t)
        out.pages.append(Page(f"S. {i}", t[: max(0, max_chars - total + len(t))]))
    if ocr and reader.pages and scanned / len(reader.pages) >= 0.5 and ocr_available():
        ocr_pages = _ocr_pdf(data, languages)
        if ocr_pages:
            for i, t in enumerate(ocr_pages):
                if i < len(out.pages) and len(out.pages[i].text) < MIN_CHARS_PER_PAGE:
                    out.pages[i].text = t
            out.ocr_used = True
    elif scanned and not ocr_available():
        out.note = "Gescannte Seiten ohne Texterkennung (Tesseract fehlt)"
    return out


def _ocr_pdf(data: bytes, languages: str) -> list[str]:
    """OCRmyPDF writes the recognised text to a sidecar file, one page per form feed. The NAS file is never changed:
    OCR runs on a temporary copy and the PDF output is discarded."""
    with tempfile.TemporaryDirectory(prefix="dossra-ocr-") as tmp:
        src, sidecar = Path(tmp) / "in.pdf", Path(tmp) / "out.txt"
        src.write_bytes(data)
        cmd = ["ocrmypdf", "--skip-text", "--output-type", "none", "--sidecar", str(sidecar), "-l", languages,
               "--rotate-pages", "--deskew", "--quiet", str(src), "-"]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=1800)
        except FileNotFoundError:
            return _ocr_pdf_python(src, sidecar, languages)
        except subprocess.CalledProcessError as exc:
            log.warning("ocrmypdf failed (%s): %s", exc.returncode, exc.stderr[-500:] if exc.stderr else "")
            return []
        except subprocess.TimeoutExpired:
            log.warning("ocrmypdf timed out")
            return []
        if not sidecar.exists():
            return []
        return [_clean(p) for p in sidecar.read_text(errors="replace").split("\f")]


def _ocr_pdf_python(src: Path, sidecar: Path, languages: str) -> list[str]:
    try:
        import ocrmypdf
    except ImportError:
        return []
    try:
        ocrmypdf.ocr(src, "-", output_type="none", sidecar=sidecar, language=languages.split("+"), skip_text=True,
                     rotate_pages=True, deskew=True, progress_bar=False)
    except Exception as exc:  # noqa: BLE001 - OCR is best effort
        log.warning("ocrmypdf failed: %s", exc)
        return []
    return [_clean(p) for p in sidecar.read_text(errors="replace").split("\f")] if sidecar.exists() else []


def _image(data: bytes, languages: str) -> Extracted:
    if not ocr_available():
        return Extracted(note="Bild ohne Texterkennung (Tesseract fehlt)")
    with tempfile.NamedTemporaryFile(suffix=".img") as f:
        f.write(data)
        f.flush()
        try:
            r = subprocess.run(["tesseract", f.name, "stdout", "-l", languages], capture_output=True, timeout=600,
                               check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return Extracted(note="Texterkennung fehlgeschlagen")
    t = _clean(r.stdout.decode(errors="replace"))
    return Extracted(pages=[Page("Bild", t)], ocr_used=True)


def _docx(data: bytes) -> Extracted:
    import docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"Word-Datei nicht lesbar: {type(exc).__name__}") from exc
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(dict.fromkeys(cells)))
    for sec in d.sections:
        for p in sec.header.paragraphs + sec.footer.paragraphs:
            if p.text.strip():
                parts.append(p.text)
    title = (d.core_properties.title or "").strip() or None
    return Extracted(pages=[Page("Dokument", _clean("\n".join(parts)))], title=title)


def _xlsx(data: bytes, max_chars: int) -> Extracted:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"Excel-Datei nicht lesbar: {type(exc).__name__}") from exc
    out = Extracted(title=(wb.properties.title or "").strip() or None)
    total = 0
    for ws in wb.worksheets:
        lines: list[str] = []
        for row in ws.iter_rows(values_only=True):
            vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if vals:
                line = " | ".join(vals)
                lines.append(line)
                total += len(line)
                if total > max_chars:
                    break
        out.pages.append(Page(f"Blatt {ws.title}", _clean("\n".join(lines))))
        if total > max_chars:
            out.note = "Sehr grosse Tabelle: nur der Anfang ist durchsuchbar"
            break
    wb.close()
    return out


def _pptx(data: bytes) -> Extracted:
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"PowerPoint-Datei nicht lesbar: {type(exc).__name__}") from exc
    out = Extracted(title=(prs.core_properties.title or "").strip() or None)
    for i, slide in enumerate(prs.slides, 1):
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            parts.append(slide.notes_slide.notes_text_frame.text)
        out.pages.append(Page(f"Folie {i}", _clean("\n".join(parts))))
    return out


_IFC_ENTITIES = ("IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCZONE",
                 "IFCPOSTALADDRESS", "IFCMATERIAL", "IFCPROPERTYSINGLEVALUE", "IFCCLASSIFICATIONREFERENCE")


def _ifc(data: bytes, max_chars: int) -> Extracted:
    """IFC (STEP text): project, site, building, storey and space names, addresses, materials and property values.
    Geometry is ignored."""
    text_ = data.decode("utf-8", errors="replace")
    words: list[str] = []
    total = 0
    for line in text_.splitlines():
        up = line[:60].upper()
        if any(f"={e}(" in up.replace(" ", "") for e in _IFC_ENTITIES):
            for s in re.findall(r"'((?:[^']|'')*)'", line):
                s = _decode_ifc_string(s.replace("''", "'")).strip()
                if s and not re.fullmatch(r"[0-9A-Za-z_$]{22}", s):  # skip GUIDs
                    words.append(s)
                    total += len(s)
        if total > max_chars:
            break
    return Extracted(pages=[Page("Modell", _clean("\n".join(dict.fromkeys(words))))])


def _decode_ifc_string(s: str) -> str:
    """\\X2\\00FC\\X0\\ -> ü (ISO 10303-21 encoding of non-ASCII characters)."""
    def x2(m: re.Match[str]) -> str:
        h = m.group(1)
        return "".join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h), 4))

    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", x2, s)
    return re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("latin-1"), s)


def _plain(data: bytes) -> Extracted:
    for enc in ("utf-8", "cp1252"):
        try:
            return Extracted(pages=[Page("Text", _clean(data.decode(enc)))])
        except UnicodeDecodeError:
            continue
    return Extracted(pages=[Page("Text", _clean(data.decode("utf-8", errors="replace")))])


def extract(data: bytes, ext: str, *, path: str | None = None, ocr: bool = True, languages: str = "deu+eng",
            max_chars: int = 2_000_000) -> Extracted:
    ext = ext.lower()
    if ext == "pdf":
        return _pdf(data, path, ocr=ocr, languages=languages, max_chars=max_chars)
    if ext in ("docx", "docm"):
        return _docx(data)
    if ext in ("xlsx", "xlsm"):
        return _xlsx(data, max_chars)
    if ext == "pptx":
        return _pptx(data)
    if ext == "ifc":
        return _ifc(data, max_chars)
    if ext in TEXT_EXT:
        return _plain(data[: max_chars * 2])
    if ext in IMAGE_EXT:
        return _image(data, languages) if ocr else Extracted()
    return Extracted(note="Nur Dateiname und Ordner durchsuchbar")
