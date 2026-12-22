"""Shared types and helpers for the extractors."""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field

# Office files are zip archives. A file that unpacks to more than this is refused (zip bomb guard).
MAX_UNZIPPED_BYTES = 1024 * 1024 * 1024

_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"}


@dataclass
class Page:
    """One citable part of a file: a PDF page ("S. 4"), a slide ("Folie 3"), a sheet ("Blatt Kosten")."""

    label: str
    text: str


@dataclass
class Extracted:
    pages: list[Page] = field(default_factory=list)
    title: str | None = None
    ocr_used: bool = False
    note: str | None = None  # shown to admins next to the file, in German
    # Facts about the file for the details panel (author, program, page format, camera ...). Keys and value types
    # are listed in extract/meta.py; values are plain JSON (str, int, list of str).
    meta: dict = field(default_factory=dict)

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


class ExtractError(Exception):
    """The file cannot be read. The message is German and is shown to admins as is."""


def clean(t: str) -> str:
    """Normalise text so that search finds it: NFC umlauts (macOS writes decomposed ones), no ligatures,
    no soft hyphens, words joined across line-end hyphens, collapsed spaces and blank lines."""
    t = unicodedata.normalize("NFC", t)
    t = t.replace("\x00", "").replace("\u00ad", "").replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    for lig, plain in _LIGATURES.items():
        t = t.replace(lig, plain)
    t = re.sub(r"(?<=[a-zäöüß])-\n(?=[a-zäöüß])", "", t)  # words hyphenated at line ends
    t = re.sub(r"[ \t\f\v]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def limit(out: Extracted, max_chars: int) -> Extracted:
    """Keep at most ``max_chars`` characters in total; later pages are cut or dropped."""
    if out.chars <= max_chars:
        return out
    kept, left = [], max_chars
    for p in out.pages:
        if left <= 0:
            break
        kept.append(Page(p.label, p.text[:left]))
        left -= len(p.text)
    out.pages = kept
    out.note = out.note or "Sehr langer Text: nur der Anfang ist durchsuchbar"
    return out


def open_zip(data: bytes, kind: str) -> zipfile.ZipFile:
    """Open an Office file (zip) or raise a German ExtractError. Office lock files (~$Name.xlsx), half-copied files
    and old binary formats renamed to .docx all end up here."""
    if not data.startswith(b"PK"):
        raise ExtractError(f"{kind} nicht lesbar: keine gültige Datei (beschädigt, Sperrdatei oder altes Format)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractError(f"{kind} nicht lesbar: Datei ist beschädigt") from exc
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED_BYTES:
        raise ExtractError(f"{kind} nicht lesbar: entpackt zu gross")
    if any(i.flag_bits & 0x1 for i in z.infolist()):
        raise ExtractError(f"{kind} ist passwortgeschützt: nur Name und Ordner durchsuchbar")
    return z


def is_encrypted_office(data: bytes) -> bool:
    """Password-protected Word/Excel/PowerPoint files are not zips but OLE containers with an EncryptedPackage."""
    return data.startswith(b"\xd0\xcf\x11\xe0") and "EncryptedPackage".encode("utf-16-le") in data
