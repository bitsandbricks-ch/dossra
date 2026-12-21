"""Video metadata (extract/video.py). The sample videos are made with ffmpeg in the test, a few KB each.

Tests that run ffprobe are skipped without FFmpeg (``apt install ffmpeg``).
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from dossra.extract import VIDEO_EXT, extract, video
from dossra.extract.video import iso6709, video_lines
from dossra.providers.builtin.local_folder import LocalFolderProvider, Settings
from dossra.providers.sdk import InvalidData, ProviderContext
from dossra.providers.sdk.capabilities import FileSource

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg missing")


def make_video(path: Path, *args: str, size: str = "320x240", seconds: int = 2, audio: bool = True) -> bytes:
    """A small test video (test pattern, optional beep) with the given ffmpeg output options."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=25:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=duration={seconds}"]
    subprocess.run([*cmd, *args, str(path)], check=True)
    return path.read_bytes()


def folder(path: Path) -> LocalFolderProvider:
    return LocalFolderProvider(ProviderContext(instance_id="test", settings=Settings(root_path=str(path))))


def text_of(ex) -> str:
    return "\n".join(p.text for p in ex.pages)


@needs_ffmpeg
def test_mp4_metadata(tmp_path):
    data = make_video(tmp_path / "drohne.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                      "-metadata", "creation_time=2025-09-20T08:15:00Z", "-metadata", "title=Baustelle Rohbau",
                      "-metadata", "comment=Drohnenflug Nord", "-metadata", "location=+47.0000+008.6000/")
    ex = extract(data, "mp4")
    assert [p.label for p in ex.pages] == ["Videoinfo"]
    t = text_of(ex)
    assert "Dauer: 0:02" in t
    assert "Auflösung: 320 x 240" in t
    assert "Bildrate: 25 fps" in t
    assert "Videoformat: H.264" in t and "Ton: AAC" in t
    assert "Aufgenommen: 20.09.2025 10:15" in t  # UTC in the file, Swiss summer time in the index
    assert "GPS: 47.000000, 8.600000" in t
    assert "Titel: Baustelle Rohbau" in t and "Kommentar: Drohnenflug Nord" in t


@needs_ffmpeg
def test_iphone_mov_tags(tmp_path):
    data = make_video(tmp_path / "IMG_0001.mov", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
                      "-movflags", "use_metadata_tags", "-metadata", "com.apple.quicktime.make=Apple",
                      "-metadata", "com.apple.quicktime.model=iPhone 15 Pro",
                      "-metadata", "com.apple.quicktime.creationdate=2025-09-20T10:15:00+0200",
                      "-metadata", "com.apple.quicktime.location.ISO6709=+46.9930+008.6050+435.000/",
                      size="1920x1080", seconds=1, audio=False)
    t = text_of(extract(data, "mov"))
    assert "Auflösung: 1920 x 1080 (Full HD)" in t
    assert "Ton: ohne" in t
    assert "Kamera: Apple iPhone 15 Pro" in t
    assert "Aufgenommen: 20.09.2025 10:15" in t  # Apple's local time is kept as is
    assert "GPS: 46.993000, 8.605000" in t


@needs_ffmpeg
def test_mkv_and_avi(tmp_path):
    mkv = make_video(tmp_path / "a.mkv", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "libopus",
                     "-metadata", "title=Begehung Dach")
    t = text_of(extract(mkv, "mkv"))
    assert "Titel: Begehung Dach" in t and "Ton: Opus" in t and "Dauer: 0:02" in t
    avi = make_video(tmp_path / "a.avi", "-c:v", "mpeg4", "-c:a", "mp3")
    t = text_of(extract(avi, "avi"))
    assert "Videoformat: MPEG-4" in t and "Ton: MP3" in t


@needs_ffmpeg
def test_large_video_read_at_both_ends(tmp_path):
    """A camera MP4 keeps its index (moov) at the end, after the video data. Start and end are enough."""
    path = tmp_path / "lang.mp4"
    make_video(path, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-crf", "10", "-c:a", "aac",
               "-metadata", "title=Langes Video", seconds=8)
    data = path.read_bytes()
    assert data.rfind(b"moov") > data.find(b"mdat")  # index at the end, like a camera file
    n = 32 * 1024
    assert len(data) > 4 * n
    head, tail = asyncio.run(folder(tmp_path).read_ends("lang.mp4", len(data), n))
    assert head == data[:n] and tail == data[-n:]
    t = text_of(extract(head, "mp4", tail=tail, size=len(data)))
    assert "Dauer: 0:08" in t and "Titel: Langes Video" in t and "Auflösung: 320 x 240" in t


@needs_ffmpeg
def test_broken_video_is_an_error(tmp_path):
    data = make_video(tmp_path / "a.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart")
    with pytest.raises(Exception, match="Video nicht lesbar"):
        extract(data[:2000], "mp4")
    with pytest.raises(Exception, match="Video nicht lesbar"):
        extract(b"not a video at all" * 10, "mov")


def test_without_ffprobe(monkeypatch):
    monkeypatch.setattr(video.shutil, "which", lambda name: None)
    ex = extract(b"\x00\x00\x00\x18ftypmp42" + b"x" * 100, "mp4")
    assert ex.pages == [] and "ffprobe fehlt" in ex.note


def test_video_extensions():
    assert {"mp4", "mov", "m4v", "mkv", "avi"} <= VIDEO_EXT


def test_video_lines_from_ffprobe_json():
    """Portrait phone video (stored landscape, rotated by -90°), 4K, 29.97 fps, HEVC, Android tags."""
    info = {"format": {"duration": "3723.4", "tags": {"creation_time": "2025-01-15T13:00:00.000000Z",
                                                      "com.android.manufacturer": "Google",
                                                      "com.android.model": "Pixel 8",
                                                      "location": "+47.0500+008.3000/"}},
            "streams": [{"codec_type": "video", "codec_name": "hevc", "width": 3840, "height": 2160,
                         "avg_frame_rate": "30000/1001", "side_data_list": [{"rotation": -90}]},
                        {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}},
                        {"codec_type": "audio", "codec_name": "aac"}]}
    assert video_lines(info) == [
        "Dauer: 1:02:03",
        "Auflösung: 2160 x 3840 (4K) Hochformat",
        "Bildrate: 29.97 fps",
        "Videoformat: H.265 (HEVC)",
        "Ton: AAC",
        "Aufgenommen: 15.01.2025 14:00",  # UTC+1 in winter
        "Kamera: Google Pixel 8",
        "GPS: 47.050000, 8.300000",
    ]


def test_video_lines_skip_unset_values():
    info = {"format": {"tags": {"creation_time": "1970-01-01T00:00:00.000000Z", "location": "+00.0000+000.0000/",
                                "make": "DJI", "model": "DJI Mini 4 Pro", "TITLE": "  "}},
            "streams": [{"codec_type": "video", "codec_name": "weirdcodec", "width": 640, "height": 480,
                         "avg_frame_rate": "0/0"}]}
    assert video_lines(info) == ["Auflösung: 640 x 480", "Videoformat: WEIRDCODEC", "Ton: ohne", "Kamera: DJI Mini 4 Pro"]


def test_iso6709():
    assert iso6709("+46.9930+008.6050+435.000/") == (46.993, 8.605)
    assert iso6709("-33.8688+151.2093/") == (-33.8688, 151.2093)
    assert iso6709("") is None and iso6709("nonsense") is None and iso6709("+00.0000+000.0000/") is None


def test_local_folder_read_ends(tmp_path):
    (tmp_path / "small.mp4").write_bytes(b"0123456789")
    (tmp_path / "big.mp4").write_bytes(bytes(range(256)) * 4)
    p = folder(tmp_path)
    assert asyncio.run(p.read_ends("small.mp4", 10, 5)) == (b"0123456789", b"")
    head, tail = asyncio.run(p.read_ends("big.mp4", 1024, 100))
    assert head == bytes(range(100)) and tail == bytes(range(156, 256))


def test_default_read_ends_reads_small_files_only():
    class Plain(FileSource):
        """A provider that cannot seek and only implements read_file."""

        async def list_files(self, cursor=None, since=None): ...
        async def list_refs(self): ...

        async def read_file(self, ref, max_bytes):
            data = b"x" * 50
            if len(data) > max_bytes:
                raise InvalidData("Datei zu gross")
            return data

    assert asyncio.run(Plain().read_ends("a.mp4", 50, 25)) == (b"x" * 50, b"")
    with pytest.raises(InvalidData):
        asyncio.run(Plain().read_ends("a.mp4", 50, 10))
