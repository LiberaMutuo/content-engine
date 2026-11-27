"""The shortlist command, tested from outside: a Sorgente in, SHORTLIST.md and preview sheets out."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from tests.media import make_video

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
ENV = dict(os.environ, PYTHONPATH=str(ROOT), CONTENT_ENGINE_WHISPER_MODEL="base")


def run(*args, cwd):
    return subprocess.run([sys.executable, "-m", "content_engine", *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, env=ENV)


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    """~30 s of talk: Italian, a pause, English, a pause, Italian again."""
    folder = tmp_path_factory.mktemp("talk")
    audio = folder / "talk.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                    "-i", FIXTURES / "speech_it.opus", "-i", FIXTURES / "speech_en.opus", "-i", FIXTURES / "speech_it.opus",
                    "-filter_complex", "[0:a]apad=pad_dur=2.5[a];[1:a]apad=pad_dur=2[b];[a][b][2:a]concat=n=3:v=0:a=1",
                    "-ar", "48000", str(audio)], check=True)
    make_video(folder / "sorgente.mp4", secs=30.0, audio=audio, text="TALK")
    r = run("shortlist", "sorgente.mp4", "--diritti", "proprio", "--id", "prova", cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    return folder, r


def test_shortlist_writes_the_markdown_the_json_and_one_preview_per_candidate(talk):
    folder, r = talk
    out = folder / "work" / "prova"
    data = json.loads((out / "shortlist.json").read_text())
    cands = data["candidates"]
    assert cands
    assert sorted(p.name for p in out.glob("cand_*.png")) == [f"cand_{n:02d}.png" for n in range(1, len(cands) + 1)]
    md = (out / "SHORTLIST.md").read_text()
    assert str(out / "SHORTLIST.md") in r.stdout
    for n, c in enumerate(cands, 1):
        assert f"## {n:02d}" in md and c["reason"] in md
        assert c["text"] and set(c["signals"]) >= {"volume_peak_db", "words_per_second"}
        assert 0 <= c["start"] < c["end"] <= 30.05


def test_preview_sheets_are_readable_images_of_six_frames(talk):
    sheet = Image.open(talk[0] / "work" / "prova" / "cand_01.png")
    assert sheet.width == 960 and sheet.height > 300


def test_the_shortlist_and_the_render_share_one_transcription(talk):
    folder, _ = talk
    cache = list((folder / "work" / "transcripts").glob("*.json"))
    assert len(cache) == 1
    before = cache[0].stat().st_mtime_ns
    (folder / "ricetta.json").write_text(json.dumps({"id": "clip_1", "source": "sorgente.mp4", "rights": "proprio",
                                                     "segments": [[0.0, 6.0]]}))
    r = run("render", "ricetta.json", cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    assert cache[0].stat().st_mtime_ns == before


def test_shortlist_refuses_a_source_without_rights(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=3.0)
    r = run("shortlist", "sorgente.mp4", cwd=tmp_path)
    assert r.returncode == 1
    assert "diritti" in r.stderr.lower()
    assert not (tmp_path / "work").exists()


def test_shortlist_of_a_silent_source_says_there_is_nothing_to_find(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=3.0, silent=True)
    r = run("shortlist", "sorgente.mp4", "--diritti", "proprio", cwd=tmp_path)
    assert r.returncode == 1
    assert "senza audio" in r.stderr.lower() and "Traceback" not in r.stderr
