"""Images: photo metadata (EXIF date, camera, author, description, GPS position) and OCR for text in the image.

No face recognition and no image content analysis.
"""

from __future__ import annotations

import io
import logging
import tempfile
from pathlib import Path

from .base import Extracted, Page, clean
from .ocr import ocr_available, ocr_image

log = logging.getLogger("dossra.extract")

# Photos larger than this are scaled down before OCR (a 50 MP photo takes minutes and finds nothing more).
OCR_MAX_PIXELS = 12_000_000
# Pillow refuses images larger than this (decompression bombs).
MAX_PIXELS = 200_000_000

_TAGS = {0x010E: "Beschreibung", 0x013B: "Autor", 0x8298: "Copyright", 0x010F: "Kamera", 0x0110: "Modell",
         0x9C9B: "Titel", 0x9C9F: "Betreff", 0x9C9C: "Kommentar", 0x9C9E: "Stichwörter", 0x9C9D: "Autor"}


def _exif_text(img) -> list[str]:  # noqa: ANN001 - PIL image
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001 - broken EXIF is common
        return []
    lines: list[str] = []
    for tag, label in _TAGS.items():
        v = exif.get(tag)
        if isinstance(v, bytes):  # Windows XP tags are UTF-16
            v = v.decode("utf-16-le", errors="replace").rstrip("\x00")
        if v and str(v).strip():
            lines.append(f"{label}: {clean(str(v))}")
    try:
        sub = exif.get_ifd(0x8769)
        taken = sub.get(0x9003) or exif.get(0x0132)
        if taken:
            d, _, t = str(taken).partition(" ")
            y, mo, day = (d.split(":") + ["", "", ""])[:3]
            if y.isdigit():
                lines.append(f"Aufgenommen: {day}.{mo}.{y} {t[:5]}".strip())
        gps = exif.get_ifd(0x8825)
        pos = _gps(gps)
        if pos:
            lines.append(f"GPS: {pos[0]:.6f}, {pos[1]:.6f}")
    except Exception:  # noqa: BLE001 - date and GPS are a bonus; the other tags are kept
        log.debug("EXIF date/GPS not readable", exc_info=True)
    return lines


def gps_position(data: bytes) -> tuple[float, float] | None:
    """(latitude, longitude) from a photo's EXIF, or None. For the map and address lookup later."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            return _gps(img.getexif().get_ifd(0x8825))
    except Exception:  # noqa: BLE001
        return None


def _gps(g: dict) -> tuple[float, float] | None:
    def deg(v: object) -> float:
        d, m, s = (float(x) for x in v)  # type: ignore[union-attr]
        return d + m / 60 + s / 3600

    try:
        lat, lon = deg(g[2]), deg(g[4])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if g.get(1) == "S":
        lat = -lat
    if g.get(3) == "W":
        lon = -lon
    if lat == 0 and lon == 0:
        return None
    return lat, lon


def extract_image(data: bytes, *, ocr: bool, languages: str) -> Extracted:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    out = Extracted()
    meta: list[str] = []
    try:
        img = Image.open(io.BytesIO(data))
        meta = _exif_text(img)
        n_frames = getattr(img, "n_frames", 1)
    except Image.DecompressionBombError:
        return Extracted(note="Bild zu gross: nur Name und Ordner durchsuchbar")
    except Exception:  # noqa: BLE001 - Pillow cannot read it: Tesseract may still read it
        img, n_frames = None, 1
    if meta:
        out.pages.append(Page("Bildinfo", "\n".join(meta)))
    if not ocr:
        return out
    if not ocr_available():
        out.note = "Bild ohne Texterkennung (Tesseract fehlt)"
        return out
    with tempfile.TemporaryDirectory(prefix="dossra-img-") as tmp:
        path = Path(tmp) / "image"
        if img is not None and n_frames == 1 and img.width * img.height > OCR_MAX_PIXELS:
            scale = (OCR_MAX_PIXELS / (img.width * img.height)) ** 0.5
            small = img.convert("RGB").resize((int(img.width * scale), int(img.height * scale)))
            path = path.with_suffix(".png")
            small.save(path)
        else:
            path.write_bytes(data)
        texts = ocr_image(path, languages)
    if texts is None:
        out.note = "Texterkennung fehlgeschlagen"
        return out
    out.ocr_used = True
    if len(texts) == 1:
        if texts[0]:
            out.pages.append(Page("Bild", texts[0]))
    else:
        out.pages += [Page(f"S. {i}", t) for i, t in enumerate(texts, 1)]
    return out
