"""The render command, tested from outside: a Ricetta and a Sorgente in, a Clip out."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.media import frame, loudness, make_video, probe

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
FAST_WHISPER = {"CONTENT_ENGINE_WHISPER_MODEL": "base"}


def render(recipe_path, cwd, env=None):
    return subprocess.run([sys.executable, "-m", "content_engine", "render", str(recipe_path)], cwd=cwd,
                          capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(ROOT), **(env or {})))


def write_recipe(folder, name="ricetta.json", **fields):
    recipe = {"id": "prova", "source": "sorgente.mp4", "rights": "proprio", "segments": [[0.5, 2.0], [3.0, 4.5]],
              "hook": "LA PROVA *PIÙ* SEMPLICE"}
    recipe.update(fields)
    recipe = {k: v for k, v in recipe.items() if v is not None}
    path = folder / name
    path.write_text(json.dumps(recipe, ensure_ascii=False))
    return path


def write_transcript(folder, words, language="it"):
    (folder / "parole.json").write_text(json.dumps({"language": language, "words": words}))
    return "parole.json"


def saved_transcript(folder):
    """The Trascrizione the engine cached for the only Sorgente of a test folder."""
    files = list((folder / "work" / "transcripts").glob("*.json"))
    assert len(files) == 1, files
    return json.loads(files[0].read_text())


def dialogue(ass, style):
    return [l for l in ass.splitlines() if l.startswith("Dialogue") and f",{style}," in l]


@pytest.fixture
def job(tmp_path):
    """A 6 s landscape Sorgente with a tone and a hand-made Trascrizione."""
    make_video(tmp_path / "sorgente.mp4", secs=6.0, size=(1920, 1080))
    write_transcript(tmp_path, [[0.6, 0.9, "uno"], [1.2, 1.5, "due"], [2.4, 2.8, "fuori"], [3.5, 3.9, "tre"]])
    return tmp_path


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    """The basic job rendered once, for the tests that only read its outputs."""
    folder = tmp_path_factory.mktemp("rendered")
    make_video(folder / "sorgente.mp4", secs=6.0, size=(1920, 1080))
    write_transcript(folder, [[0.6, 0.9, "uno"], [1.2, 1.5, "due"], [2.4, 2.8, "fuori"], [3.5, 3.9, "tre"]])
    r = render(write_recipe(folder, transcript="parole.json"), cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    return folder, r


def test_render_makes_a_vertical_clip_as_long_as_its_segments(rendered):
    folder, r = rendered
    clip = folder / "out" / "prova" / "prova.mp4"
    p = probe(clip)
    assert (p["width"], p["height"]) == (1080, 1920)
    assert abs(p["duration"] - 3.0) < 0.1
    assert str(clip) in r.stdout


def test_render_levels_audio_to_the_platform_standard(rendered):
    integrated, peak = loudness(rendered[0] / "out" / "prova" / "prova.mp4")
    assert abs(integrated - -14.0) <= 1.0
    assert peak < -1.0


def test_render_leaves_only_the_clip_and_its_captions(rendered):
    assert sorted(p.name for p in (rendered[0] / "out" / "prova").iterdir()) == ["prova.ass", "prova.mp4"]


def test_captions_follow_only_the_words_inside_the_segments_in_clip_time(rendered):
    ass = (rendered[0] / "out" / "prova" / "prova.ass").read_text()
    assert "UNO" in ass and "DUE" in ass and "TRE" in ass
    assert "FUORI" not in ass
    # "tre" is at 3.5 s in the Sorgente: 1.5 s of the first Segmento + 0.5 s into the second = 2.0 s in the Clip
    tre = next(l for l in dialogue(ass, "Pop") if "TRE" in l)
    assert tre.split(",")[1] == "0:00:02.00"


def hook_band(clip, t, top=150, bottom=350):
    """Pixels of the hook area (talk layouts: centred at y=250): white box, red accent."""
    img = frame(clip, t)[top:bottom].astype(int)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    return int(((r > 232) & (g > 232) & (b > 232)).sum()), int(((r > 185) & (g < 95) & (b < 105)).sum())


def test_the_hook_opens_the_clip_with_its_accent_word(rendered):
    clip = rendered[0] / "out" / "prova" / "prova.mp4"
    whites, reds = hook_band(clip, 0.3)
    assert whites > 5000 and reds > 50                  # the white box, *PIÙ* in red
    assert hook_band(clip, 2.8)[0] > 5000               # still there at the end (no final question)


def test_a_hook_on_two_lines_keeps_both_lines(job):
    r = render(write_recipe(job, transcript="parole.json", hook="RIGA UNO\nRIGA *DUE*"), cwd=job)
    assert r.returncode == 0, r.stdout + r.stderr
    clip = job / "out" / "prova" / "prova.mp4"
    one_line = hook_band(clip, 0.5, 250 - 45, 250 + 45)[0]
    two_lines = hook_band(clip, 0.5, 120, 380)[0]
    assert two_lines > 1.6 * one_line                   # a taller box: two lines of type


@pytest.mark.parametrize("rights", [None, "boh", "Cliente"])
def test_render_refuses_a_source_without_valid_rights(job, rights):
    r = render(write_recipe(job, transcript="parole.json", rights=rights), cwd=job)
    assert r.returncode != 0
    assert "diritti" in r.stderr.lower()
    assert not (job / "out").exists()


@pytest.mark.parametrize("fields, word", [
    ({"segments": [[5.0, 9.0]]}, "segmento"),
    ({"segments": [[5]]}, "segmento"),
    ({"segments": ["abc"]}, "segmento"),
    ({"id": "../fuori"}, "id"),
    ({"id": "con spazio"}, "id"),
    ({"transcript": "manca.json"}, "trascrizione"),
])
def test_bad_recipes_stop_with_a_plain_message_not_a_traceback(job, fields, word):
    r = render(write_recipe(job, **{"transcript": "parole.json", **fields}), cwd=job)
    assert r.returncode == 1
    assert word in r.stderr.lower()
    assert "Traceback" not in r.stderr


def test_an_id_that_looks_like_an_internal_file_name_keeps_its_captions(job):
    r = render(write_recipe(job, transcript="parole.json", id="clip"), cwd=job)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (job / "out" / "clip" / "clip.ass").is_file()


def test_a_preview_cut_far_from_the_story_does_not_blow_up_memory(tmp_path):
    # preview at 15 s, then the story from 1 s: cutting one decoded input twice buffers every frame in between
    make_video(tmp_path / "sorgente.mp4", secs=16.5, size=(1280, 720))
    write_transcript(tmp_path, [])
    recipe = write_recipe(tmp_path, transcript="parole.json", segments=[[15.0, 16.0], [1.0, 16.0]])
    script = ("import resource, subprocess, sys; "
              f"r = subprocess.run([sys.executable, '-m', 'content_engine', 'render', {str(recipe)!r}]); "
              "print(r.returncode, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)")
    out = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True,
                         env=dict(os.environ, PYTHONPATH=str(ROOT))).stdout.split()
    code, peak_kb = int(out[-2]), int(out[-1])
    assert code == 0
    assert peak_kb < 400_000, f"peak memory {peak_kb // 1024} MB"


def test_a_source_without_audio_gives_a_silent_clip_and_says_so(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=3.0, silent=True)
    r = render(write_recipe(tmp_path, segments=[[0.0, 2.0]]), cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "senza audio" in r.stdout.lower()
    p = probe(tmp_path / "out" / "prova" / "prova.mp4")
    assert p["has_audio"] and abs(p["duration"] - 2.0) < 0.1


def test_a_mute_audio_track_does_not_break_the_render(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=3.0, silent=True)
    muted = tmp_path / "muto.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp_path / "sorgente.mp4"), "-f", "lavfi",
                    "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                    "-shortest", str(muted)], check=True)
    write_transcript(tmp_path, [])
    r = render(write_recipe(tmp_path, source="muto.mp4", transcript="parole.json", segments=[[0.0, 2.0]]),
               cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "muto" in r.stdout.lower()
    assert abs(probe(tmp_path / "out" / "prova" / "prova.mp4")["duration"] - 2.0) < 0.1


@pytest.mark.parametrize("video_secs, audio_secs, word", [(4.5, 6.0, "video"), (6.0, 4.5, "audio")])
def test_segments_must_fit_both_the_video_and_the_audio(tmp_path, video_secs, audio_secs, word):
    make_video(tmp_path / "v.mp4", secs=video_secs, silent=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(tmp_path / "v.mp4"), "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={audio_secs}", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", str(tmp_path / "sorgente.mp4")], check=True)
    write_transcript(tmp_path, [])
    r = render(write_recipe(tmp_path, transcript="parole.json", segments=[[3.0, 5.5]]), cwd=tmp_path)
    assert r.returncode == 1
    assert word in r.stderr.lower()


def test_real_speech_is_levelled_too_not_only_a_steady_tone(tmp_path):
    # speech has far higher peaks than a tone: the limiter must not eat the loudness gained
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    write_transcript(tmp_path, [[0.5, 1.0, "ciao"]])
    r = render(write_recipe(tmp_path, transcript="parole.json", segments=[[3.2, 4.4], [0.0, 7.0]]), cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    integrated, peak = loudness(tmp_path / "out" / "prova" / "prova.mp4")
    assert abs(integrated - -14.0) <= 1.0
    assert peak < -1.0


@pytest.mark.parametrize("lang, expected_words", [("it", ["TUTTI", "MINUTO"]), ("en", ["EVERYONE", "CLIP"])])
def test_without_a_transcript_render_transcribes_the_source_in_its_language(tmp_path, lang, expected_words):
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / f"speech_{lang}.opus")
    r = render(write_recipe(tmp_path, segments=[[0.0, 7.0]]), cwd=tmp_path, env=FAST_WHISPER)
    assert r.returncode == 0, r.stdout + r.stderr
    transcript = saved_transcript(tmp_path)
    assert transcript["language"] == lang
    assert all(len(w) == 3 and w[0] <= w[1] for w in transcript["words"])
    ass = (tmp_path / "out" / "prova" / "prova.ass").read_text()
    for word in expected_words:
        assert word in ass


def test_the_recipe_can_force_the_language_when_detection_is_wrong(tmp_path):
    # Italian speech, English forced: proof that the field is obeyed, not that the result is good
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    r = render(write_recipe(tmp_path, segments=[[0.0, 7.0]], language="en"), cwd=tmp_path, env=FAST_WHISPER)
    assert r.returncode == 0, r.stdout + r.stderr
    assert saved_transcript(tmp_path)["language"] == "en"


def test_a_new_source_with_the_same_id_is_transcribed_again(tmp_path):
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    recipe = write_recipe(tmp_path, segments=[[0.0, 7.0]])
    assert render(recipe, cwd=tmp_path, env=FAST_WHISPER).returncode == 0
    make_video(tmp_path / "nuovo.mp4", secs=7.0, audio=FIXTURES / "speech_en.opus")
    shutil.move(tmp_path / "nuovo.mp4", tmp_path / "sorgente.mp4")
    r = render(recipe, cwd=tmp_path, env=FAST_WHISPER)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CIAO" not in (tmp_path / "out" / "prova" / "prova.ass").read_text()
    assert saved_transcript(tmp_path)["language"] == "en"


def test_a_long_source_clip_does_not_inherit_an_unsure_shortlist_language(tmp_path, monkeypatch):
    # the Shortlist said "la" at 35%: the clip must detect again (and get Italian), not force Latin silently
    import content_engine.render as rn
    from content_engine import transcript as tr
    from content_engine.recipe import load_recipe
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CONTENT_ENGINE_WHISPER_MODEL", "base")
    monkeypatch.setattr(rn, "LONG_SOURCE", 5)
    make_video(tmp_path / "sorgente.mp4", secs=7.0, audio=FIXTURES / "speech_it.opus")
    src = tmp_path / "sorgente.mp4"
    tr.CACHE_DIR.mkdir(parents=True)
    tr.cache_path(src, None).write_text(json.dumps({"key": tr._cache_key(src, None), "model": "base",
                                                     "language": "la", "language_probability": 0.35, "words": []}))
    result = rn.render(load_recipe(write_recipe(tmp_path, segments=[[0.0, 7.0]])))
    words = json.loads((tmp_path / "work" / "prova" / "segments_transcript.json").read_text())
    assert words["language"] == "it"
    assert "TUTTI" in result.clip.with_suffix(".ass").read_text()


@pytest.mark.parametrize("code", ["pt-BR", "IT"])
def test_a_wrong_language_code_in_the_recipe_is_a_plain_error(job, code):
    r = render(write_recipe(job, transcript="parole.json", language=code), cwd=job)
    assert r.returncode == 1 and "lingua" in r.stderr and "Traceback" not in r.stderr
