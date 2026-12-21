"""Plain text, CSV, Markdown, XML, JSON and HTML."""

from __future__ import annotations

import html
import re

from .base import Extracted, Page, clean

_BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))


def decode(data: bytes) -> str:
    """Text files on a Swiss NAS are UTF-8, Windows-1252 (old PCs) or UTF-16 (Excel "Unicode text" exports)."""
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(enc, errors="replace")
    if len(data) >= 4 and data[1:4:2] == b"\x00\x00" and data[0] and data[2]:
        return data.decode("utf-16-le", errors="replace")  # UTF-16 without BOM: every second byte is zero
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def strip_html(t: str) -> str:
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", t)
    return html.unescape(re.sub(r"<[^>]+>", " ", t))


def extract_text(data: bytes, ext: str) -> Extracted:
    t = decode(data)
    if ext in ("html", "htm"):
        t = strip_html(t)
    return Extracted(pages=[Page("Text", clean(t))])
