"""Videos: metadata only (duration, resolution, frame rate, codecs, recording date, camera, GPS position, title and
comment tags), read with ``ffprobe`` from FFmpeg. No speech-to-text and no image content analysis.

Videos are large, so the indexer does not read them whole: it reads the first and the last ``VIDEO_READ_BYTES`` of the
file (``FileSource.read_ends``). That is enough for ffprobe: MP4/MOV keep their index (the ``moov`` box) at the start
or at the end, MKV and AVI keep their headers at the start. The two parts are written to a sparse temporary file of
the real size, so ffprobe sees the file as it is on the NAS with zeros in the middle.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .base import Extracted, ExtractError, Page, clean

log = logging.getLogger("dossra.extract")

# Bytes read from the start and from the end of a video. Small videos (up to twice this) are read whole.
VIDEO_READ_BYTES = 16 * 1024 * 1024
# ffprobe only reads headers, so this is generous.
FFPROBE_SECONDS = 60

# Recording times in "creation_time" are UTC; the office sees them in Swiss time like photo dates.
_LOCAL_TZ = ZoneInfo("Europe/Zurich")

_CODECS = {"h264": "H.264", "hevc": "H.265 (HEVC)", "av1": "AV1", "vp8": "VP8", "vp9": "VP9", "prores": "ProRes",
           "mpeg4": "MPEG-4", "mpeg2video": "MPEG-2", "mjpeg": "Motion JPEG", "dvvideo": "DV", "aac": "AAC",
           "mp3": "MP3", "ac3": "AC-3", "eac3": "E-AC-3", "opus": "Opus", "vorbis": "Vorbis", "flac": "FLAC",
           "alac": "ALAC"}

# Text tags worth searching. Keys are lower case (MKV writes TITLE, MP4 writes title).
_TEXT_TAGS = {"title": "Titel", "com.apple.quicktime.title": "Titel", "description": "Beschreibung",
              "com.apple.quicktime.description": "Beschreibung", "comment": "Kommentar",
              "com.apple.quicktime.comment": "Kommentar", "artist": "Autor", "author": "Autor",
              "com.apple.quicktime.author": "Autor", "copyright": "Copyright", "keywords": "Stichwörter",
              "com.apple.quicktime.keywords": "Stichwörter"}
_MAKE_TAGS = ("com.apple.quicktime.make", "make", "com.android.manufacturer")
_MODEL_TAGS = ("com.apple.quicktime.model", "model", "com.android.model")
_LOCATION_TAGS = ("com.apple.quicktime.location.iso6709", "location", "location-eng")


def ffprobe_available() -> bool:
    return shutil.which("ffprobe") is not None


def extract_video(head: bytes, tail: bytes, size: int) -> Extracted:
    """Metadata of a video as one page "Videoinfo". ``head`` is the start of the file, ``tail`` its end (empty if
    ``head`` is the whole file) and ``size`` the real file size."""
    if not ffprobe_available():
        return Extracted(note="Video ohne Metadaten (ffprobe fehlt)")
    info = _ffprobe(head, tail, size)
    lines = video_lines(info)
    return Extracted(pages=[Page("Videoinfo", "\n".join(lines))] if lines else [], meta=video_facts(lines, info))


def video_facts(lines: list[str], info: dict) -> dict:
    """Duration (seconds), pixels, day taken, camera and GPS for the details panel, from the Videoinfo lines."""
    values = dict(line.split(": ", 1) for line in lines if ": " in line)
    out: dict = {}
    seconds = _number((info.get("format") or {}).get("duration"))
    if seconds:
        out["duration"] = round(seconds)
    size = re.match(r"(\d+) x (\d+)", values.get("Auflösung", ""))
    if size:
        out["pixels"] = f"{size.group(1)} × {size.group(2)}"
    taken = re.match(r"(\d\d)\.(\d\d)\.(\d{4})", values.get("Aufgenommen", ""))
    if taken:
        out["taken"] = f"{taken.group(3)}-{taken.group(2)}-{taken.group(1)}"
    for label, key in (("Kamera", "camera"), ("GPS", "gps")):
        if values.get(label):
            out[key] = values[label]
    return out


def _ffprobe(head: bytes, tail: bytes, size: int, kind: str = "Video") -> dict:
    with tempfile.TemporaryDirectory(prefix="dossra-video-") as tmp:
        path = Path(tmp) / "video"
        with path.open("wb") as fh:
            fh.write(head)
            if tail:
                fh.seek(max(size - len(tail), len(head)))
                fh.write(tail)
            fh.truncate(max(size, len(head)))  # sparse: the middle takes no disk space
        try:
            run = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                                 capture_output=True, timeout=FFPROBE_SECONDS, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ExtractError(f"{kind} nicht lesbar: Zeitüberschreitung") from exc
    try:
        info = json.loads(run.stdout or b"{}")
    except ValueError:
        info = {}
    if not info.get("streams"):
        log.debug("ffprobe failed: %s", run.stderr[:500])
        raise ExtractError(f"{kind} nicht lesbar: Datei ist beschädigt oder unvollständig")
    return info


def video_lines(info: dict) -> list[str]:
    """ffprobe's JSON (``-show_format -show_streams``) as German lines, e.g. "Dauer: 1:02:03"."""
    fmt = info.get("format") or {}
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    tags = _tags(fmt, *streams)
    lines: list[str] = []

    seconds = _number(fmt.get("duration")) or _number((video or {}).get("duration"))
    if seconds:
        lines.append(f"Dauer: {_duration(seconds)}")
    if video:
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        if w and h:
            if abs(_rotation(video)) == 90:
                w, h = h, w
            label = _resolution_name(w, h)
            lines.append(f"Auflösung: {w} x {h}" + (f" ({label})" if label else "")
                         + (" Hochformat" if h > w else ""))
        fps = _fps(video.get("avg_frame_rate") or video.get("r_frame_rate"))
        if fps:
            lines.append(f"Bildrate: {fps} fps")
        if video.get("codec_name"):
            lines.append(f"Videoformat: {_codec(video['codec_name'])}")
    lines.append(f"Ton: {_codec(audio['codec_name'])}" if audio and audio.get("codec_name") else "Ton: ohne")

    taken = _recorded(tags)
    if taken:
        lines.append(f"Aufgenommen: {taken}")
    make = next((tags[k] for k in _MAKE_TAGS if tags.get(k)), "")
    model = next((tags[k] for k in _MODEL_TAGS if tags.get(k)), "")
    camera = model if make and model.lower().startswith(make.lower()) else f"{make} {model}".strip()
    if camera:
        lines.append(f"Kamera: {camera}")
    pos = next((p for p in (iso6709(tags.get(k, "")) for k in _LOCATION_TAGS) if p), None)
    if pos:
        lines.append(f"GPS: {pos[0]:.6f}, {pos[1]:.6f}")
    for key, label in _TEXT_TAGS.items():
        line = f"{label}: {tags[key]}" if tags.get(key) else ""
        if line and line not in lines:
            lines.append(line)
    return [clean(line) for line in lines]


def iso6709(value: str) -> tuple[float, float] | None:
    """(latitude, longitude) from an ISO 6709 position as phones write it ("+47.0000+008.6000+435.000/")."""
    m = re.match(r"\s*([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", value or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if (lat == 0 and lon == 0) or abs(lat) > 90 or abs(lon) > 180:
        return None
    return lat, lon


def _tags(*parts: dict) -> dict[str, str]:
    """Tags of the container and the streams, keys in lower case. The container's tags win."""
    out: dict[str, str] = {}
    for part in parts:
        for k, v in (part.get("tags") or {}).items():
            if str(v).strip():
                out.setdefault(k.lower(), str(v).strip())
    return out


def _recorded(tags: dict[str, str]) -> str | None:
    """Recording time as "20.09.2025 10:15". Apple's creationdate carries the local time zone; creation_time is UTC."""
    for key in ("com.apple.quicktime.creationdate", "date_recorded", "creation_time", "date"):
        raw = tags.get(key)
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace(" ", "T", 1))
        except ValueError:
            continue
        if dt.year < 1990:  # 1904/1970: the camera had no clock set
            continue
        if dt.tzinfo is not None and key != "com.apple.quicktime.creationdate":
            dt = dt.astimezone(_LOCAL_TZ)
        return dt.strftime("%d.%m.%Y %H:%M")
    return None


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            return int(_number(side["rotation"]) or 0)
    return int(_number((stream.get("tags") or {}).get("rotate")) or 0)


def _resolution_name(w: int, h: int) -> str:
    short = min(w, h)
    if short >= 4320:
        return "8K"
    if short >= 2160:
        return "4K"
    if short >= 1440:
        return "QHD"
    if short >= 1080:
        return "Full HD"
    if short >= 720:
        return "HD"
    return ""


def _fps(rate: str | None) -> str | None:
    try:
        num, _, den = (rate or "").partition("/")
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return None
    if not 0 < fps < 1000:
        return None
    return f"{fps:.2f}".rstrip("0").rstrip(".")


def _codec(name: str) -> str:
    return _CODECS.get(name.lower(), name.upper())


def _duration(seconds: float) -> str:
    s = round(seconds)
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _number(v: object) -> float | None:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
