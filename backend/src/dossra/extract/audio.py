"""Music and audiobooks: tags only (title, album, artist, track, year, genre, duration), read with ``ffprobe`` like
videos (``video.py``). The file is read at both ends only, the same way. Switched off by default; System ›
Funktionen › "Musik und Hörbücher" switches it on (modules/features.py)."""

from __future__ import annotations

from .base import Extracted, Page, clean
from .video import _duration, _ffprobe, _number, _tags, ffprobe_available

AUDIO_EXT = {"mp3", "m4a", "m4b", "aac", "flac", "ogg", "opus", "wav", "aiff", "aif", "wma"}

_LABELS = {"title": "Titel", "album": "Album", "artist": "Interpret", "album_artist": "Albuminterpret",
           "composer": "Komponist", "genre": "Genre", "date": "Jahr", "track": "Titelnummer", "comment": "Kommentar"}


def extract_audio(head: bytes, tail: bytes, size: int) -> Extracted:
    """Tags of a music file or audiobook as one page "Audioinfo"."""
    if not ffprobe_available():
        return Extracted(note="Audiodatei ohne Angaben (ffprobe fehlt)")
    info = _ffprobe(head, tail, size, kind="Audiodatei")
    lines = audio_lines(info)
    title = _tags(info.get("format") or {}).get("title")
    return Extracted(pages=[Page("Audioinfo", "\n".join(lines))] if lines else [], title=title or None)


def audio_lines(info: dict) -> list[str]:
    """ffprobe's JSON as German lines, e.g. "Interpret: Muster Quartett"."""
    fmt = info.get("format") or {}
    tags = _tags(fmt, *(info.get("streams") or []))
    lines = [f"{label}: {tags[key]}" for key, label in _LABELS.items() if tags.get(key)]
    seconds = _number(fmt.get("duration"))
    if seconds:
        lines.append(f"Dauer: {_duration(seconds)}")
    return [clean(line) for line in lines]
