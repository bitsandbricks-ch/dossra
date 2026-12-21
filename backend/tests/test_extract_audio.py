"""Music and audiobook tags (extract/audio.py). The sample is made with ffmpeg in the test. Skipped without FFmpeg."""

from __future__ import annotations

import shutil
import subprocess

import pytest

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg missing")


def test_audio_lines_from_ffprobe_json():
    from dossra.extract.audio import audio_lines

    info = {"format": {"duration": "185.2", "tags": {"TITLE": "Abendlied", "ARTIST": "Muster Quartett",
                                                     "album": "Lieder", "genre": "Klassik"}}}
    assert audio_lines(info) == ["Titel: Abendlied", "Album: Lieder", "Interpret: Muster Quartett", "Genre: Klassik",
                                 "Dauer: 3:05"]


@needs_ffmpeg
def test_mp3_tags_are_searchable(tmp_path):
    from dossra.extract import extract

    out = tmp_path / "lied.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-metadata", "title=Abendlied", "-metadata", "artist=Muster Quartett", "-metadata", "album=Lieder",
                    str(out)], check=True)
    ex = extract(out.read_bytes(), "mp3", size=out.stat().st_size)
    text = ex.pages[0].text
    assert ex.pages[0].label == "Audioinfo" and ex.title == "Abendlied"
    assert "Interpret: Muster Quartett" in text and "Album: Lieder" in text and "Dauer: 0:02" in text
