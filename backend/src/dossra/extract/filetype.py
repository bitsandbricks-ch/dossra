"""What a file really is, from its first bytes, not only from its name (Mike: "like the Linux file command").

``detect()`` asks libmagic, the library behind ``file`` (python-magic; the Docker image has libmagic1). Without it,
a short list of signatures and a text check do the same for the types Dossra reads. ``resolve()`` then decides how to
read a file: the extension is only a hint. So a log without an extension is read as text, a PDF named ``.txt`` is read
as a PDF, and a binary file named ``.txt`` is not read as text. When name and content disagree, ``resolve()`` says so
in German; the office sees it as the file's note, and the source browser lists it under "Probleme".
"""

from __future__ import annotations

import logging

log = logging.getLogger("dossra.extract")

SNIFF_BYTES = 8192  # how much of a file detect() looks at

try:  # libmagic is optional: without it the signatures below are used
    import magic as _magic
except ImportError:  # pragma: no cover - depends on the system
    _magic = None

# What detect() returns, in words for notes.
LABELS = {
    "pdf": "PDF", "docx": "Word-Dokument", "xlsx": "Excel-Tabelle", "pptx": "PowerPoint", "zip": "ZIP-Archiv",
    "ole": "altes Office-Format", "jpg": "JPEG-Bild", "png": "PNG-Bild", "tif": "TIFF-Bild", "heic": "HEIC-Bild",
    "mp4": "Video", "mov": "Video", "text": "Text", "binary": "Binärdatei",
}

_MIME = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/zip": "zip",
    "application/x-ole-storage": "ole", "application/cdfv2": "ole", "application/msword": "ole",
    "application/vnd.ms-excel": "ole", "application/vnd.ms-powerpoint": "ole",
    "image/jpeg": "jpg", "image/png": "png", "image/tiff": "tif", "image/heic": "heic",
    "video/mp4": "mp4", "video/quicktime": "mov",
    "application/json": "text", "application/xml": "text", "application/x-ndjson": "text",
}

_SIGNATURES = (
    (b"%PDF-", "pdf"), (b"PK\x03\x04", "zip"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"), (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"), (b"II*\x00", "tif"), (b"MM\x00*", "tif"),
)

TEXT_LIKE = {"txt", "md", "csv", "tsv", "log", "xml", "json", "html", "htm", "ifc", "dxf"}
OFFICE = {"docx", "docm", "xlsx", "xlsm", "pptx"}
IMAGES = {"jpg", "jpeg", "png", "tif", "tiff"}


def looks_like_text(sample: bytes) -> bool:
    """No NUL bytes, and valid UTF-8 (or a Windows/Latin-1 text with hardly any control characters)."""
    if not sample or b"\x00" in sample:
        return False
    for cut in range(4):  # the sample may end inside a UTF-8 character
        try:
            sample[: len(sample) - cut].decode("utf-8")
            return True
        except UnicodeDecodeError:
            continue
    controls = sum(1 for b in sample if b < 32 and b not in (9, 10, 12, 13))
    return controls / len(sample) < 0.01


def detect(head: bytes) -> str:
    """The kind of file from its first bytes: one of LABELS' keys."""
    sample = head[:SNIFF_BYTES]
    if _magic is not None:
        try:
            mime = _magic.from_buffer(sample, mime=True)
        except Exception as exc:  # noqa: BLE001 - fall back to the signatures
            log.debug("libmagic failed: %r", exc)
        else:
            if mime in _MIME:
                return _MIME[mime]
            if mime.startswith("text/"):
                return "text"
            if mime not in ("application/octet-stream", "application/x-empty", "inode/x-empty"):
                # Something libmagic knows that Dossra has no reader for. Many CAD and model exports are plain text
                # with a non-text MIME type (DXF is image/vnd.dxf, IFC/STEP model/step, SVG image/svg+xml): if the
                # bytes are text, it is text. Only real binaries (DWG, ZIP flavours, ...) are binary.
                return "text" if looks_like_text(sample) else "binary"
    for sig, kind in _SIGNATURES:
        if sample.startswith(sig):
            return kind
    if sample[4:12] in (b"ftypqt  ", b"ftypmp42", b"ftypisom", b"ftypM4V "):
        return "mp4"
    return "text" if looks_like_text(sample) else "binary"


def resolve(ext: str, head: bytes, readable: set[str]) -> tuple[str | None, str | None]:
    """How to read a file named ``*.ext`` that starts with ``head``: (the extension to read it as, or None for name
    only; a note when name and content disagree). ``readable``: the extensions extract() reads."""
    if not head.strip(b"\x00 \t\r\n"):
        return (ext if ext in readable else None), None  # empty: extract() says "Leere Datei"
    kind = detect(head)
    label = LABELS.get(kind, kind)
    if kind == "zip" and ext != "zip":
        # Many formats are ZIPs inside (.pages, .idml, .ifczip, .skp exports ...): only a file named .zip is read
        # as an archive, the others keep their own rules below.
        readable = readable - {"zip"}
    if ext in TEXT_LIKE:
        if kind == "text":
            return ext, None
        if kind in readable:
            return kind, f"Endung .{ext}, Inhalt ist {label}: als {label} gelesen"
        return None, f"Endung .{ext}, Inhalt ist {label}, kein Text"
    if ext in OFFICE:
        if kind in OFFICE or kind == "zip":
            return ext, None
        return _other(ext, kind, label, readable)
    if ext == "pdf":
        return ("pdf", None) if kind == "pdf" else _other(ext, kind, label, readable)
    if ext in IMAGES:
        return (ext, None) if kind in IMAGES or kind == "binary" else _other(ext, kind, label, readable)
    if ext in readable:  # videos and anything else extract() reads: trust the name
        return ext, None
    # A name Dossra does not read (no extension, .bak, .1, .dwg, ...): read it if the content is something it reads.
    if kind == "text":
        return "txt", None
    if kind in readable:
        return kind, (f"Endung .{ext}, Inhalt ist {label}: als {label} gelesen" if ext else None)
    return None, None


def _other(ext: str, kind: str, label: str, readable: set[str]) -> tuple[str | None, str]:
    if kind in readable:
        return kind, f"Endung .{ext}, Inhalt ist {label}: als {label} gelesen"
    return None, f"Endung .{ext} passt nicht zum Inhalt ({label})"
