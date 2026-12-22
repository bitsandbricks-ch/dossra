"""Facts about a file for the details panel (board "Dateiansicht: Treffer und Metadaten").

Every extractor may fill ``Extracted.meta``; the indexer stores it in ``document.meta`` and the file API returns it.
The web app (pages/files/FileFacts.tsx) decides labels and groups. Keys, all optional:

- every type: ``author``, ``last_modified_by``, ``program``, ``created`` (ISO date), ``revision``, ``words`` (int),
  ``language`` (German name, e.g. "Deutsch")
- PDF: ``page_format`` ("A4 hoch"); plans also ``plan_number``, ``scale`` ("1:100"), ``plan_index`` ("C")
- Word: ``comments`` (int), ``tracked_changes`` (bool)
- Excel: ``sheets`` (list), ``rows`` (int), ``formulas`` (int), ``external_links`` (int)
- PowerPoint: ``slides`` (int), ``notes`` (int), ``slide_titles`` (list)
- scans: ``ocr_pages`` (list of page labels read by OCR), ``uncertain_pages`` (OCR pages where less than half
  of the text looks like words)
- photos and videos: ``pixels`` ("4032 × 3024"), ``camera``, ``lens``, ``exposure``, ``taken`` (ISO date),
  ``gps`` ("47.002100, 8.651400"), videos also ``duration`` (seconds)
- IFC: ``schema``, ``program``, ``project``, ``building``, ``storeys`` (int), ``elements`` (int), ``element_types`` (list of
  "Wände 214"), ``spaces`` (int)
- DXF: ``layers`` (int), ``layer_names`` (list), ``units``, ``version``, ``blocks`` (list); plan facts as for PDF
- e-mail: ``sender``, ``recipients`` (list), ``subject``, ``sent`` (ISO), ``attachments`` (list)
- ZIP: ``files`` (int), ``folders`` (int), ``unpacked_bytes`` (int), ``contents`` (list of "Pläne (31)")
- CSV: ``rows`` (int), ``columns`` (int), ``column_names`` (list), ``encoding``, ``delimiter``

Nothing here may raise: a fact that can't be read is left out.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET  # noqa: S405 - Office XML from the NAS; callers refuse DOCTYPE/ENTITY first
from collections import Counter
from datetime import datetime

from .base import Page

# A few very common words per language. The language with the most hits names the text.
_STOPWORDS = {
    "Deutsch": {"und", "der", "die", "das", "nicht", "mit", "ist", "für", "auf", "den", "von", "werden", "sind", "eine"},
    "Französisch": {"et", "le", "la", "les", "des", "est", "pour", "une", "dans", "pas", "sur", "avec", "sont", "du"},
    "Italienisch": {"e", "il", "di", "che", "la", "per", "non", "una", "sono", "con", "del", "della", "gli", "nel"},
    "Englisch": {"the", "and", "of", "to", "is", "for", "with", "that", "on", "are", "this", "be", "by", "not"},
}

# Stored as meta["v"]. Files read with an older version (or before facts existed) are read again for their facts
# only, without OCR (job index.read_facts). Raise it when an extractor learns new facts.
FACTS_VERSION = 2

# Facts that describe who took a photo, with what and where: dropped when photo metadata is switched off.
PHOTO_FACTS = {"author", "camera", "lens", "exposure", "taken", "gps"}

_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def words(pages: list[Page]) -> int:
    return sum(len(_WORD.findall(p.text)) for p in pages)


def language(pages: list[Page], sample: int = 20_000) -> str | None:
    """The main language of the text, or None when there is too little to tell."""
    text = " ".join(p.text for p in pages)[:sample].lower()
    found = Counter(w for w in _WORD.findall(text) if any(w in sw for sw in _STOPWORDS.values()))
    if sum(found.values()) < 8:
        return None
    score = {lang: sum(found[w] for w in sw) for lang, sw in _STOPWORDS.items()}
    return max(score, key=score.get)


def text_facts(pages: list[Page]) -> dict:
    """Word count and language for any file with text."""
    out: dict = {}
    n = words(pages)
    if n:
        out["words"] = n
    lang = language(pages)
    if lang:
        out["language"] = lang
    return out


# --- dates --------------------------------------------------------------------------------------------------------

def pdf_date(v: object) -> str | None:
    """PDF dates look like D:20250312094500+01'00'. Returns the day as 2025-03-12."""
    m = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?", str(v or ""))
    if not m:
        return None
    y, mo, d = m.group(1), m.group(2) or "01", m.group(3) or "01"
    return _iso_day(y, mo, d)


def iso_date(v: object) -> str | None:
    """2025-03-12T09:45:00Z, a datetime or 2025:03:12 09:45:00 (EXIF) -> 2025-03-12."""
    if isinstance(v, datetime):
        return v.date().isoformat()
    m = re.match(r"(\d{4})[-:](\d{2})[-:](\d{2})", str(v or "").strip())
    return _iso_day(*m.groups()) if m else None


def _iso_day(y: str, mo: str, d: str) -> str | None:
    try:
        day = datetime(int(y), int(mo), int(d))
    except ValueError:
        return None
    return day.date().isoformat() if 1980 <= day.year <= 2100 else None


# --- PDF ----------------------------------------------------------------------------------------------------------

# ISO 216 sizes in mm (short side, long side).
_SIZES = {"A0": (841, 1189), "A1": (594, 841), "A2": (420, 594), "A3": (297, 420), "A4": (210, 297), "A5": (148, 210)}


def page_format(width_pt: float, height_pt: float) -> str | None:
    """"A4 hoch", "A1 quer", or "420 × 900 mm" for plan formats that fit no A size."""
    w, h = width_pt * 25.4 / 72, height_pt * 25.4 / 72
    if w <= 0 or h <= 0:
        return None
    short, long_ = sorted((w, h))
    side = "hoch" if h >= w else "quer"
    for name, (a, b) in _SIZES.items():
        if abs(short - a) <= 6 and abs(long_ - b) <= 6:
            return f"{name} {side}"
    return f"{round(w)} × {round(h)} mm"


def pdf_meta(reader) -> dict:  # noqa: ANN001 - pypdf PdfReader
    out: dict = {}
    try:
        info = reader.metadata or {}
        author = _text(info.get("/Author"))
        program = next((v for v in (_text(info.get("/Creator")), _text(info.get("/Producer")))
                        if v and v.lower() not in ("(unspecified)", "unknown", "unbekannt")), "")
        created = pdf_date(info.get("/CreationDate"))
        if author:
            out["author"] = author
        if program:
            out["program"] = program
        if created:
            out["created"] = created
    except Exception:  # noqa: BLE001, S110 - broken metadata is common; the facts are a bonus
        pass
    try:
        box = reader.pages[0].mediabox
        rotated = int(reader.pages[0].get("/Rotate") or 0) % 180 == 90
        w, h = float(box.width), float(box.height)
        fmt = page_format(h, w) if rotated else page_format(w, h)
        if fmt:
            out["page_format"] = fmt
    except Exception:  # noqa: BLE001, S110
        pass
    return out


# Title block on a plan: "Plan-Nr. 2417-AR-201", "Massstab 1:100", "Index C".
_PLAN_NO = re.compile(r"(?:plan[\s-]*(?:nr|nummer)\.?|plannr\.?)\s*[:.]?\s*([A-Z0-9][A-Z0-9._/-]{3,30})", re.IGNORECASE)
_SCALE = re.compile(r"(?:massstab|maßstab|mst\.?|scale)\s*[:.]?\s*(1\s*:\s*\d{1,5})", re.IGNORECASE)
_SCALE_ANY = re.compile(r"\b(1\s*:\s*(?:1|2|5|10|20|25|50|100|200|250|500|1000|2000|2500|5000))\b")
_INDEX = re.compile(r"\b(?:index|revision|rev\.)\s*[:.]?\s*([A-Z]|\d{1,2})\b", re.IGNORECASE)


def plan_info(text: str) -> dict:
    """Plan number, scale and index from a plan's title block, when the text has them."""
    out: dict = {}
    if m := _PLAN_NO.search(text):
        out["plan_number"] = m.group(1).strip(".-")
    if m := _SCALE.search(text) or _SCALE_ANY.search(text):
        out["scale"] = re.sub(r"\s+", "", m.group(1))
    if out and (m := _INDEX.search(text)):  # "Index" alone is too common in other documents
        out["plan_index"] = m.group(1).upper()
    return out


# --- Office (docProps) --------------------------------------------------------------------------------------------

_CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_DCT = "{http://purl.org/dc/terms/}"
_EP = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"


def office_meta(core: ET.Element | None, app: ET.Element | None) -> dict:
    """Author, last editor, revision and creation day from docProps/core.xml; program from docProps/app.xml."""
    out: dict = {}
    if core is not None:
        for key, tag in (("author", f"{_DC}creator"), ("last_modified_by", f"{_CP}lastModifiedBy"),
                         ("revision", f"{_CP}revision")):
            v = _text(core.findtext(tag))
            if v:
                out[key] = v
        created = iso_date(core.findtext(f"{_DCT}created"))
        if created:
            out["created"] = created
    if app is not None:
        name = _text(app.findtext(f"{_EP}Application"))
        version = _text(app.findtext(f"{_EP}AppVersion"))
        if name:
            # "Microsoft Office Word" + "16.0000" -> "Microsoft Office Word 16"; a name with its own version stays
            major = version.split(".")[0] if version and not re.search(r"\d", name) else ""
            out["program"] = f"{name} {major}".strip()
    return out


def _text(v: object) -> str | None:
    t = " ".join(str(v or "").replace("\x00", "").split())
    return t[:200] or None


# --- scans ----------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"\S+")


def looks_garbled(text: str) -> bool:
    """True when less than half of the tokens of an OCR page look like words or numbers (a bad scan, a photo)."""
    tokens = _TOKEN.findall(text)
    if len(tokens) < 10:
        return False
    good = sum(1 for t in tokens if re.fullmatch(r"[(«\"']?([^\W\d_]{2,}|[\d.,'/:-]+)[)»\"'.,;:!?%]*", t))
    return good / len(tokens) < 0.5


def ocr_facts(pages: list[Page], ocr_nos: list[int]) -> dict:
    """Which pages Dossra read with OCR (1-based numbers) and which of them came out garbled."""
    labels = [pages[no - 1].label or f"S. {no}" for no in ocr_nos if 0 < no <= len(pages)]
    uncertain = [pages[no - 1].label or f"S. {no}" for no in ocr_nos
                 if 0 < no <= len(pages) and looks_garbled(pages[no - 1].text)]
    out: dict = {}
    if labels:
        out["ocr_pages"] = labels
    if uncertain:
        out["uncertain_pages"] = uncertain
    return out
