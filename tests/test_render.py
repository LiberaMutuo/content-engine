"""The render command, tested from outside: a Ricetta and a Sorgente in, a Clip out."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.media import loudness, make_video, probe

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def render(recipe_path, cwd, env=None):
    return subprocess.run([sys.executable, "-m", "content_engine", "render", str(recipe_path)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT), **(env or {})))


def write_recipe(folder, **fields):
    recipe = {"id": "prova", "source": "sorgente.mp4", "rights": "proprio", "segments": [[0.5, 2.0], [3.0, 4.5]],
              "hook": "LA PROVA *PIÙ* SEMPLICE"}
    recipe.update(fields)
    recipe = {k: v for k, v in recipe.items() if v is not None}
    path = folder / "ricetta.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False))
    return path


@pytest.fixture
def job(tmp_path):
    """A 6 s landscape Sorgente with a tone and a hand-made Trascrizione."""
    make_video(tmp_path / "sorgente.mp4", secs=6.0, size=(1920, 1080))
    words = {"language": "it", "words": [[0.6, 0.9, "uno"], [1.2, 1.5, "due"], [2.4, 2.8, "fuori"], [3.5, 3.9, "tre"]]}
    (tmp_path / "parole.json").write_text(json.dumps(words))
    return tmp_path


def test_render_makes_a_vertical_clip_as_long_as_its_segments(job):
    r = render(write_recipe(job, words="parole.json"), cwd=job)
    assert r.returncode == 0, r.stdout + r.stderr
    clip = job / "out" / "prova" / "prova.mp4"
    p = probe(clip)
    assert (p["width"], p["height"]) == (1080, 1920)
    assert abs(p["duration"] - 3.0) < 0.1
    assert str(clip) in r.stdout


def test_render_levels_audio_to_the_platform_standard(job):
    r = render(write_recipe(job, words="parole.json"), cwd=job)
    assert r.returncode == 0, r.stdout + r.stderr
    integrated, peak = loudness(job / "out" / "prova" / "prova.mp4")
    assert abs(integrated - -14.0) <= 1.0
    assert peak < -1.0


def test_captions_follow_only_the_words_inside_the_segments_in_clip_time(job):
    render(write_recipe(job, words="parole.json"), cwd=job)
    ass = (job / "out" / "prova" / "prova.ass").read_text()
    assert "UNO" in ass and "DUE" in ass and "TRE" in ass
    assert "FUORI" not in ass
    # "tre" is at 3.5 s in the Sorgente: 1.5 s of the first Segmento + 0.5 s into the second = 2.0 s in the Clip
    tre = next(l for l in ass.splitlines() if "TRE" in l and l.startswith("Dialogue"))
    assert tre.split(",")[1] == "0:00:02.00"


def test_the_hook_opens_the_clip_with_its_accent_word(job):
    render(write_recipe(job, words="parole.json"), cwd=job)
    ass = (job / "out" / "prova" / "prova.ass").read_text()
    hook = next(l for l in ass.splitlines() if l.startswith("Dialogue") and ",Hook," in l)
    assert hook.split(",")[1] == "0:00:00.00"
    assert "PIÙ" in hook and "*" not in hook


@pytest.mark.parametrize("rights", [None, "boh"])
def test_render_refuses_a_source_without_valid_rights(job, rights):
    r = render(write_recipe(job, words="parole.json", rights=rights), cwd=job)
    assert r.returncode != 0
    assert "diritti" in (r.stdout + r.stderr).lower()
    assert not (job / "out" / "prova" / "prova.mp4").exists()


def test_render_rejects_segments_outside_the_source(job):
    r = render(write_recipe(job, words="parole.json", segments=[[5.0, 9.0]]), cwd=job)
    assert r.returncode != 0
    assert "segment" in (r.stdout + r.stderr).lower()


@pytest.mark.parametrize("lang, expected_words", [("it", ["TUTTI", "MINUTO"]), ("en", ["EVERYONE", "CLIP"])])
def test_without_a_transcript_render_transcribes_the_source_in_its_language(tmp_path, lang, expected_words):
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / f"speech_{lang}.opus")
    r = render(write_recipe(tmp_path, segments=[[0.0, 7.0]]), cwd=tmp_path,
               env={"CONTENT_ENGINE_WHISPER_MODEL": "base"})
    assert r.returncode == 0, r.stdout + r.stderr
    transcript = json.loads((tmp_path / "work" / "prova" / "transcript.json").read_text())
    assert transcript["language"] == lang
    assert all(len(w) == 3 and w[0] <= w[1] for w in transcript["words"])
    ass = (tmp_path / "out" / "prova" / "prova.ass").read_text()
    for word in expected_words:
        assert word in ass


def test_the_recipe_can_force_the_language_when_detection_is_wrong(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    r = render(write_recipe(tmp_path, segments=[[0.0, 7.0]], language="it"), cwd=tmp_path,
               env={"CONTENT_ENGINE_WHISPER_MODEL": "base"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((tmp_path / "work" / "prova" / "transcript.json").read_text())["language"] == "it"


def test_real_speech_is_levelled_too_not_only_a_steady_tone(tmp_path):
    # speech has far higher peaks than a tone: the limiter must not eat the loudness gained
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    words = {"language": "it", "words": [[0.5, 1.0, "ciao"]]}
    (tmp_path / "parole.json").write_text(json.dumps(words))
    r = render(write_recipe(tmp_path, words="parole.json", segments=[[3.2, 4.4], [0.0, 7.0]]), cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    integrated, peak = loudness(tmp_path / "out" / "prova" / "prova.mp4")
    assert abs(integrated - -14.0) <= 1.0
    assert peak < -1.0
