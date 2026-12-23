"""PDF: the text layer page by page, and OCR for scanned pages (also in mixed PDFs)."""

from __future__ import annotations

import io
import logging
import re

from .base import Extracted, ExtractError, Page, clean
from .meta import ocr_facts, pdf_meta, plan_info
from .ocr import ocr_available, ocr_pdf

# pypdf logs every small defect ("EOF marker not found", "Ignoring wrong pointing object"). Broken PDFs are normal
# on a NAS; we report them per file instead.
logging.getLogger("pypdf").setLevel(logging.ERROR)

# A page with fewer characters than this is treated as a scan (page numbers or a scanner stamp are not text).
MIN_CHARS_PER_PAGE = 25
# Scanned pages beyond this are not OCRed (a 1000-page archive scan would block the queue for hours).
OCR_MAX_PAGES = 300

# Titles that PDF writers put into the metadata on their own. They are worse than the file name.
_JUNK_TITLE = re.compile(r"^(microsoft (word|excel|powerpoint) - |untitled|unbenannt|dokument\d*$|document\d*$|"
                         r"präsentation\d*$|folie \d+$)|\.(docx?|xlsx?|pptx?|indd|dwg|pln|pdf|tmp)$", re.IGNORECASE)


def clean_title(title: object) -> str | None:
    t = clean(str(title or ""))[:500]
    if not t or _JUNK_TITLE.search(t):
        return None
    return t


def extract_pdf(data: bytes, *, ocr: bool, languages: str) -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError

    if b"%PDF" not in data[:1024]:
        raise ExtractError("PDF nicht lesbar: keine gültige PDF-Datei")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Many PDFs are "encrypted" only to forbid printing or copying: they open with an empty password.
            if not reader.decrypt(""):
                raise ExtractError("PDF ist passwortgeschützt: nur Name und Ordner durchsuchbar")
        n_pages = len(reader.pages)
    except ExtractError:
        raise
    except FileNotDecryptedError as exc:
        raise ExtractError("PDF ist passwortgeschützt: nur Name und Ordner durchsuchbar") from exc
    except NotImplementedError as exc:  # unsupported encryption algorithm
        raise ExtractError("PDF ist verschlüsselt (Verfahren nicht unterstützt): nur Name und Ordner durchsuchbar") from exc
    except Exception as exc:  # noqa: BLE001 - broken PDFs are common on a NAS
        raise ExtractError(f"PDF nicht lesbar: Datei ist beschädigt ({type(exc).__name__})") from exc

    out = Extracted()
    try:
        out.title = clean_title(reader.metadata.title if reader.metadata else None)
    except Exception:  # noqa: BLE001 - broken metadata must not lose the text
        out.title = None

    scanned: list[int] = []
    for i in range(n_pages):
        try:
            t = clean(reader.pages[i].extract_text() or "")
        except Exception:  # noqa: BLE001 - one bad page must not lose the rest
            t = ""
        if len(t) < MIN_CHARS_PER_PAGE:
            scanned.append(i + 1)
        out.pages.append(Page(f"S. {i + 1}", t))
    out.meta = pdf_meta(reader)
    out.meta.update(_plan_facts(out))

    if not scanned:
        return out
    if not ocr:
        out.note = "Gescannte Seiten ohne Texterkennung (OCR für diese Quelle aus oder Datei zu gross)"
        return out
    if not ocr_available():
        out.note = "Gescannte Seiten ohne Texterkennung (Tesseract fehlt)"
        return out
    todo = scanned[:OCR_MAX_PAGES]
    texts = ocr_pdf(data, languages, todo)
    if texts is None:
        out.note = "Texterkennung fehlgeschlagen: gescannte Seiten sind nicht durchsuchbar"
        return out
    read = []
    for no, t in texts.items():
        if len(t) > len(out.pages[no - 1].text):
            out.pages[no - 1].text = t
            out.ocr_used = True
            read.append(no)
    out.meta.update(ocr_facts(out.pages, sorted(read)))
    if read:
        out.meta.update(_plan_facts(out))  # a scanned plan: the title block is only known now
    if len(scanned) > OCR_MAX_PAGES:
        out.note = f"Sehr langer Scan: Texterkennung nur für die ersten {OCR_MAX_PAGES} gescannten Seiten"
    return out


def _plan_facts(out: Extracted) -> dict:
    """Title block facts for plans: a page larger than A4, or a first page that names a plan number."""
    first = out.pages[0].text if out.pages else ""
    facts = plan_info(first)
    fmt = str(out.meta.get("page_format", ""))
    is_plan = "plan_number" in facts or (fmt and not fmt.startswith(("A4", "A5")))
    return facts if is_plan else {}
