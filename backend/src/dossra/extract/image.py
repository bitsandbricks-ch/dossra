"""Images: photo metadata (EXIF date, camera, lens, author, description, GPS position, pixel size; IPTC title,
caption, keywords and place as written by Lightroom or Photo Mechanic) and OCR for text in the image.

No face recognition and no image content analysis.
"""

from __future__ import annotations

import io
import logging
import re
import tempfile
from pathlib import Path

from .base import Extracted, Page, clean
from .meta import iso_date
from .ocr import ocr_available, ocr_image

log = logging.getLogger("dossra.extract")

# Photos larger than this are scaled down before OCR (a 50 MP photo takes minutes and finds nothing more).
OCR_MAX_PIXELS = 12_000_000
# Pillow refuses images larger than this (decompression bombs).
MAX_PIXELS = 200_000_000

_TAGS = {0x010E: "Beschreibung", 0x013B: "Autor", 0x8298: "Copyright", 0x010F: "Kamera", 0x0110: "Modell",
         0x9C9B: "Titel", 0x9C9F: "Betreff", 0x9C9C: "Kommentar", 0x9C9E: "Stichwörter", 0x9C9D: "Autor"}

# IPTC datasets (record 2) that photographers and photo tools fill in.
_IPTC = {(2, 5): "Titel", (2, 120): "Beschreibung", (2, 25): "Stichwörter", (2, 80): "Autor", (2, 90): "Ort",
         (2, 92): "Ort", (2, 95): "Kanton", (2, 101): "Land", (2, 116): "Copyright"}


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
        lens = str(sub.get(0xA434) or "").strip(" \x00")
        if lens:
            lines.append(f"Objektiv: {clean(lens)}")
        exposure = _exposure(sub)
        if exposure:
            lines.append(f"Belichtung: {exposure}")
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


def _exposure(sub: dict) -> str | None:
    """1/120 s · f/1.5 · ISO 50 from the EXIF sub-IFD."""
    parts = []
    try:
        t = sub.get(0x829A)
        if t:
            t = float(t)
            parts.append(f"1/{round(1 / t)} s" if 0 < t < 1 else f"{t:g} s")
        f = sub.get(0x829D)
        if f:
            parts.append(f"f/{float(f):g}")
        iso = sub.get(0x8827)
        if iso:
            parts.append(f"ISO {iso[0] if isinstance(iso, tuple) else iso}")
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return " · ".join(parts) or None


# Lines of the "Bildinfo" page that become facts for the details panel (extract/meta.py).
_FACTS = {"Autor": "author", "Objektiv": "lens", "Belichtung": "exposure", "GPS": "gps"}


def photo_facts(lines: list[str]) -> dict:
    """Camera, lens, exposure, day taken, GPS and pixel size from the "Bildinfo" lines."""
    values = dict(line.split(": ", 1) for line in lines if ": " in line)
    out = {key: values[label] for label, key in _FACTS.items() if values.get(label)}
    make, model = values.get("Kamera", ""), values.get("Modell", "")
    camera = model if make and model.lower().startswith(make.lower()) else f"{make} {model}".strip()
    if camera:
        out["camera"] = camera
    taken = values.get("Aufgenommen", "")
    if m := re.match(r"(\d{2})\.(\d{2})\.(\d{4})", taken):
        day = iso_date(f"{m.group(3)}-{m.group(2)}-{m.group(1)}")
        if day:
            out["taken"] = day
    if m := re.match(r"(\d+) x (\d+)", values.get("Grösse", "")):
        out["pixels"] = f"{m.group(1)} × {m.group(2)}"
    return out


def _iptc_text(img) -> list[str]:  # noqa: ANN001 - PIL image
    from PIL import IptcImagePlugin

    try:
        info = IptcImagePlugin.getiptcinfo(img) or {}
    except Exception:  # noqa: BLE001 - broken IPTC blocks are common
        return []
    lines: list[str] = []
    for key, label in _IPTC.items():
        values = info.get(key)
        if values is None:
            continue
        values = values if isinstance(values, list) else [values]
        text = ", ".join(_decode(v) for v in values if v.strip())
        if text:
            lines.append(f"{label}: {clean(text)}")
    return lines


def _decode(v: bytes) -> str:
    """IPTC text is UTF-8 in current tools, Latin-1 in old ones."""
    try:
        return v.decode("utf-8").strip()
    except UnicodeDecodeError:
        return v.decode("latin-1").strip()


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
        meta += [line for line in _iptc_text(img) if line not in meta]
        meta.append(f"Grösse: {img.width} x {img.height} Pixel")
        n_frames = getattr(img, "n_frames", 1)
    except Image.DecompressionBombError:
        return Extracted(note="Bild zu gross: nur Name und Ordner durchsuchbar")
    except Exception:  # noqa: BLE001 - Pillow cannot read it: Tesseract may still read it
        img, n_frames = None, 1
    if meta:
        out.pages.append(Page("Bildinfo", "\n".join(meta)))
        out.meta = photo_facts(meta)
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
