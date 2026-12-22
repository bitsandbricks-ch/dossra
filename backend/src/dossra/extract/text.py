"""Plain text, CSV, Markdown, XML, JSON and HTML."""

from __future__ import annotations

import csv
import html
import re

from .base import Extracted, Page, clean

_BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
_NAMES = {"utf-8": "UTF-8", "utf-16-le": "UTF-16", "utf-16-be": "UTF-16"}
_DELIMITERS = {";": "Semikolon", ",": "Komma", "\t": "Tabulator", "|": "Senkrechter Strich"}


def decode(data: bytes) -> str:
    """Text files on a Swiss NAS are UTF-8, Windows-1252 (old PCs) or UTF-16 (Excel "Unicode text" exports)."""
    return decode_named(data)[0]


def decode_named(data: bytes) -> tuple[str, str]:
    """The text and the name of the encoding it was in (for the details panel)."""
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(enc, errors="replace"), _NAMES[enc]
    if len(data) >= 4 and data[1:4:2] == b"\x00\x00" and data[0] and data[2]:
        return data.decode("utf-16-le", errors="replace"), "UTF-16"  # every second byte is zero
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "Windows-1252"


def strip_html(t: str) -> str:
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", t)
    return html.unescape(re.sub(r"<[^>]+>", " ", t))


def extract_text(data: bytes, ext: str) -> Extracted:
    t, encoding = decode_named(data)
    if ext in ("html", "htm"):
        t = strip_html(t)
    meta = csv_facts(t, encoding) if ext in ("csv", "tsv") else {}
    return Extracted(pages=[Page("Text", clean(t))], meta=meta)


def csv_facts(text: str, encoding: str) -> dict:
    """Rows (without the header), columns, column names, delimiter and encoding of a CSV export."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return {}
    head = lines[0]
    delimiter = max(_DELIMITERS, key=lambda d: (head.count(d), d == ";"))  # Swiss Excel writes ";"
    if not head.count(delimiter):
        return {"rows": len(lines), "encoding": encoding}
    names = [n.strip().strip('"').strip() for n in next(csv.reader([head], delimiter=delimiter))]
    out: dict = {"rows": len(lines) - 1, "columns": len(names), "delimiter": _DELIMITERS[delimiter],
                 "encoding": encoding}
    if any(names):
        out["column_names"] = [n for n in names if n][:30]
    return out
