"""Text recognition (OCR) with OCRmyPDF and Tesseract.

The NAS file is never changed: OCR runs on a temporary copy, only the recognised text is kept and the PDF output is
discarded (``--output-type none``).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import clean

log = logging.getLogger("dossra.extract")

# Seconds per page for OCRmyPDF, plus a fixed start-up allowance. A 300-page scan may take up to ~1.5 hours.
OCR_SECONDS_PER_PAGE = 20
OCR_SECONDS_BASE = 60
# CPU cores per OCR run. Small on purpose: the server also answers searches while it indexes.
OCR_JOBS = 2
IMAGE_OCR_TIMEOUT = 300


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def page_ranges(pages: list[int]) -> str:
    """[1, 2, 3, 7] -> "1-3,7" (OCRmyPDF's --pages syntax, 1-based)."""
    out: list[str] = []
    start = prev = None
    for p in sorted(pages):
        if start is None:
            start = prev = p
        elif p == prev + 1:
            prev = p
        else:
            out.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = p
    if start is not None:
        out.append(f"{start}-{prev}" if start != prev else str(start))
    return ",".join(out)


def ocr_pdf(data: bytes, languages: str, pages: list[int]) -> dict[int, str] | None:
    """OCR the given pages (1-based) of a PDF. Returns {page number: text}, or None when OCR failed.

    Pages that already have text are skipped by OCRmyPDF (``--skip-text``), so a mixed PDF only costs the scanned
    pages. The sidecar file has one entry per page, separated by form feeds."""
    if not pages:
        return {}
    with tempfile.TemporaryDirectory(prefix="dossra-ocr-") as tmp:
        src, sidecar = Path(tmp) / "in.pdf", Path(tmp) / "out.txt"
        src.write_bytes(data)
        if shutil.which("ocrmypdf") is None:
            return _ocr_pdf_python(src, sidecar, languages, pages)
        cmd = ["ocrmypdf", "--skip-text", "--output-type", "none", "--sidecar", str(sidecar), "-l", languages,
               "--rotate-pages", "--deskew", "--invalidate-digital-signatures", "--jobs", str(OCR_JOBS),
               "--pages", page_ranges(pages), "--quiet", str(src), "-"]
        timeout = OCR_SECONDS_BASE + OCR_SECONDS_PER_PAGE * len(pages)
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=timeout)
        except subprocess.CalledProcessError as exc:
            err = exc.stderr.decode(errors="replace")[-500:] if exc.stderr else ""
            log.warning("ocrmypdf failed (exit %s): %s", exc.returncode, err)
            return None
        except subprocess.TimeoutExpired:
            log.warning("ocrmypdf timed out after %s s", timeout)
            return None
        return _read_sidecar(sidecar, pages)


def _ocr_pdf_python(src: Path, sidecar: Path, languages: str, pages: list[int]) -> dict[int, str] | None:
    """Same as the command line, through the ocrmypdf Python package (used when the ``ocrmypdf`` command is not on
    the PATH, e.g. in a plain virtualenv)."""
    try:
        import ocrmypdf
    except ImportError:
        return None
    try:
        ocrmypdf.ocr(src, "-", output_type="none", sidecar=sidecar, language=languages.split("+"), skip_text=True,
                     rotate_pages=True, deskew=True, invalidate_digital_signatures=True, jobs=OCR_JOBS,
                     pages=page_ranges(pages), progress_bar=False)
    except Exception as exc:  # noqa: BLE001 - OCR is best effort
        log.warning("ocrmypdf failed: %s", exc)
        return None
    return _read_sidecar(sidecar, pages)


def _read_sidecar(sidecar: Path, pages: list[int]) -> dict[int, str] | None:
    if not sidecar.exists():
        return None
    parts = sidecar.read_text(errors="replace").split("\f")
    out: dict[int, str] = {}
    for no in pages:
        if no - 1 < len(parts):
            t = parts[no - 1]
            if not t.lstrip().startswith("[OCR skipped"):
                out[no] = clean(t)
    return out


def ocr_image(path: Path, languages: str) -> list[str] | None:
    """OCR an image file with Tesseract. Multi-page TIFFs give one string per page. None when OCR failed."""
    try:
        # One thread per Tesseract run: its own threads make a single image barely faster but use twice the CPU,
        # and the indexer already runs several files side by side (DOSSRA_INDEX_WORKERS).
        r = subprocess.run(["tesseract", str(path), "stdout", "-l", languages], capture_output=True,
                           timeout=IMAGE_OCR_TIMEOUT, check=True, env=os.environ | {"OMP_THREAD_LIMIT": "1"})
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as exc:
        log.warning("tesseract failed: %s", exc)
        return None
    pages = r.stdout.decode(errors="replace").split("\f")
    if len(pages) > 1 and not pages[-1].strip():
        pages = pages[:-1]
    return [drop_noise(clean(p)) for p in pages]


def drop_noise(text: str) -> str:
    """Photos without text make Tesseract produce junk like "|| ~ ee =". Keep only lines that look like words:
    at least half of the tokens have two or more letters or digits."""
    keep = []
    for line in text.splitlines():
        tokens = line.split()
        if not tokens:
            continue
        good = sum(1 for t in tokens if sum(c.isalnum() for c in t) >= 2)
        if good * 2 >= len(tokens):
            keep.append(line)
    return "\n".join(keep)
