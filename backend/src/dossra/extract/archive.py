"""ZIP archives: the list of files inside (so "Plankopf.dwg" finds the ZIP it was sent in) and how many files,
folders and bytes it holds. Only the table of contents is read: nothing is unpacked, so a "ZIP bomb" costs
nothing. Encrypted ZIPs list their names too.
"""

from __future__ import annotations

import io
import zipfile
from collections import Counter

from .base import Extracted, ExtractError, Page, clean

MAX_NAMES = 5000  # names listed in the text; the counts cover every file


def extract_zip(data: bytes) -> Extracted:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, EOFError) as exc:
        raise ExtractError("ZIP-Archiv nicht lesbar: Datei ist beschädigt oder unvollständig") from exc
    files = [i for i in infos if not i.is_dir() and not _junk(i.filename)]
    folders = {i.filename.rstrip("/") for i in infos if i.is_dir()}
    for f in files:  # folders that only show up in file paths
        parts = f.filename.split("/")[:-1]
        folders.update("/".join(parts[:n]) for n in range(1, len(parts) + 1))
    folders = {f for f in folders if f and not _junk(f)}
    names = [clean(f.filename) for f in files]

    meta: dict = {"files": len(files), "folders": len(folders),
                  "unpacked_bytes": sum(f.file_size for f in files)}
    tops = Counter(n.split("/")[0] if "/" in n else "" for n in names)
    contents = [f"{top} ({count})" for top, count in tops.most_common(8) if top]
    if contents:
        meta["contents"] = contents
    text = "\n".join(names[:MAX_NAMES])
    return Extracted(pages=[Page("Inhalt", text)] if text else [], meta=meta)


def _junk(name: str) -> bool:
    """macOS adds __MACOSX/ and .DS_Store to every ZIP it makes."""
    return name.startswith("__MACOSX") or name.rsplit("/", 1)[-1] in (".DS_Store", "Thumbs.db")
