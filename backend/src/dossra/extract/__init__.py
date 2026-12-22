"""Text from the files on the NAS: PDF (with OCR for scanned pages), Word, Excel, PowerPoint, plain text, images
(EXIF/IPTC metadata and OCR), music and audiobooks (tags), videos (duration, resolution, codecs, recording date,
GPS), IFC models (names of project, site, building, storeys, spaces, property values) and DXF drawings (text, title
block, layers). Other files
(ArchiCAD .pln, DWG, old .doc) are found by name and path only.

Each result is a list of pages so that hits can be cited as "S. 4", "Folie 3" or "Blatt Kosten".

``extract()`` never raises anything but ``ExtractError``, whose message is German and shown to admins as is
("PDF ist passwortgeschützt: ..."). One file per format lives next to this one: ``pdf.py``, ``office.py``,
``image.py``, ``video.py``, ``ifc.py``, ``text.py``; OCR is in ``ocr.py``. See docs/extraction.md.
"""

from __future__ import annotations

import logging

from .archive import extract_zip
from .audio import AUDIO_EXT, extract_audio
from .base import Extracted, ExtractError, Page, clean, limit
from .dxf import extract_dxf
from .ifc import extract_ifc
from .image import extract_image, gps_position
from .mail import extract_eml
from .ocr import ocr_available
from .office import extract_docx, extract_pptx, extract_xlsx
from .pdf import MIN_CHARS_PER_PAGE, extract_pdf
from .text import extract_text
from .video import VIDEO_READ_BYTES, extract_video, ffprobe_available

__all__ = ["AUDIO_EXT", "IMAGE_EXT", "MIN_CHARS_PER_PAGE", "NAME_ONLY", "READ_ENDS",
           "SUPPORTED", "TEXT_EXT", "VIDEO_EXT", "VIDEO_READ_BYTES",
           "ExtractError", "Extracted", "Page", "clean", "extract", "ffprobe_available", "gps_position", "is_junk_file",
           "ocr_available"]

log = logging.getLogger("dossra.extract")

TEXT_EXT = {"txt", "md", "csv", "tsv", "log", "xml", "json", "html", "htm"}
IMAGE_EXT = {"jpg", "jpeg", "png", "tif", "tiff"}
VIDEO_EXT = {"mp4", "m4v", "mov", "mkv", "avi"}
# Read at both ends only (metadata), see FileSource.read_ends.
READ_ENDS = VIDEO_EXT | AUDIO_EXT
SUPPORTED = {"pdf", "docx", "docm", "xlsx", "xlsm", "pptx", "ifc", "dxf", "eml", "zip"} | TEXT_EXT | IMAGE_EXT | READ_ENDS
NAME_ONLY = {"pln", "pla", "dwg", "doc", "xls", "ppt", "skp", "3dm", "rvt", "msg", "heic", "ifczip"}

# macOS writes "._name" files (AppleDouble) next to every file it copies to a NAS. They hold Finder data, no text.
_APPLEDOUBLE = b"\x00\x05\x16\x07"


def is_junk_file(name: str) -> bool:
    """Files that are never worth indexing: Office lock files, macOS Finder files, Windows thumbnails."""
    base = name.rsplit("/", 1)[-1]
    return (base.startswith(("~$", "._", ".~lock.")) or base in (".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r"))


def extract(data: bytes, ext: str, *, path: str | None = None, ocr: bool = True, languages: str = "deu+eng",
            max_chars: int = 2_000_000, tail: bytes = b"", size: int | None = None) -> Extracted:
    """Text of one file, page by page. ``ext`` is the file extension without dot; ``path`` is only used to spot
    junk files and in log messages.

    Videos and audio only: for a large file ``data`` is the start of the file, ``tail`` its end and ``size`` the real file size
    (see ``FileSource.read_ends``). Without them ``data`` is the whole file."""
    ext = ext.lower().lstrip(".")
    if path and is_junk_file(path):
        return Extracted(note="Systemdatei (Sperrdatei oder Finder-Datei): nicht durchsuchbar")
    if not data.strip(b"\x00 \t\r\n"):
        return Extracted(note="Leere Datei")
    if data.startswith(_APPLEDOUBLE):
        return Extracted(note="macOS-Zusatzdatei: nicht durchsuchbar")
    try:
        if ext in VIDEO_EXT:
            out = extract_video(data, tail, size or len(data))
        elif ext in AUDIO_EXT:
            out = extract_audio(data, tail, size or len(data))
        else:
            out = _dispatch(data, ext, ocr=ocr, languages=languages, max_chars=max_chars)
    except ExtractError:
        raise
    except MemoryError as exc:
        raise ExtractError("Datei zu gross zum Lesen") from exc
    except Exception as exc:  # noqa: BLE001 - one odd file must never stop indexing
        log.warning("extract failed for %s (%s): %r", path or "file", ext, exc)
        raise ExtractError(f"Datei nicht lesbar ({type(exc).__name__})") from exc
    return limit(out, max_chars)


def _dispatch(data: bytes, ext: str, *, ocr: bool, languages: str, max_chars: int) -> Extracted:
    if ext == "pdf":
        return extract_pdf(data, ocr=ocr, languages=languages)
    if ext in ("docx", "docm"):
        return extract_docx(data)
    if ext in ("xlsx", "xlsm"):
        return extract_xlsx(data, max_chars)
    if ext == "pptx":
        return extract_pptx(data)
    if ext == "ifc":
        return extract_ifc(data, max_chars)
    if ext == "dxf":
        return extract_dxf(data)
    if ext == "eml":
        return extract_eml(data)
    if ext == "zip":
        return extract_zip(data)
    if ext in TEXT_EXT:
        return extract_text(data[: max_chars * 4], ext)
    if ext in IMAGE_EXT:
        return extract_image(data, ocr=ocr, languages=languages)
    return Extracted(note="Nur Dateiname und Ordner durchsuchbar")
