"""The clean voice (ticket 14): high-pass, DeepFilterNet3 noise removal, light compression; then the render levels
it to -14 LUFS. Tested on the fixture voice with synthetic room noise (a PC fan, mains hum, USB mic hiss):
the noise in the pauses must drop by at least 10 dB, the voice must stay, nothing may move in time."""
import hashlib
import json
import subprocess

import numpy as np
import pytest

from content_engine import voice
from content_engine.errors import RecipeError, RenderError
from tests.media import FIXTURES, loudness, make_take
from tests.test_render import render, write_recipe, write_transcript

SR = voice.SR


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x.astype(np.float64)))) + 1e-12)


def pink(n, seed=7):
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    spec[1:] /= np.sqrt(f[1:])
    spec[0] = 0
    return np.fft.irfft(spec, n).astype(np.float32)


NOISES = {
    "ventola": lambda n: pink(n),
    "ronzio": lambda n: (np.sin(2 * np.pi * 50 * np.arange(n) / SR) + 0.4 * np.sin(2 * np.pi * 150 * np.arange(n) / SR)
                         + 0.2 * pink(n, 3)).astype(np.float32),
    "fruscio": lambda n: np.random.default_rng(5).standard_normal(n).astype(np.float32),
}


@pytest.fixture(scope="module")
def take():
    """1 s of room, the fixture voice, 1 s of room: the clean voice and where the pauses are."""
    speech = load(FIXTURES / "speech_it.opus")
    clean = np.concatenate([np.zeros(SR, np.float32), speech, np.zeros(SR, np.float32)])
    clean *= 0.25 / np.abs(clean).max()
    pauses = np.zeros(len(clean), bool)
    pauses[:int(0.85 * SR)] = pauses[-int(0.85 * SR):] = True
    return clean, pauses


def noisy(take, kind, snr_db=10):
    clean, pauses = take
    noise = NOISES[kind](len(clean))
    noise *= 10 ** ((rms_db(clean[~pauses & (np.abs(clean) > 0)]) - snr_db - rms_db(noise)) / 20)
    return clean + noise


def room_under_voice(x, take):
    """How far the room in the pauses sits under the voice (dB): the chain sets its own level, so only this
    ratio says how much noise went."""
    clean, pauses = take
    return rms_db(x[~pauses & (np.abs(clean) > 0.01)]) - rms_db(x[pauses])


@pytest.mark.parametrize("kind", NOISES)
def test_the_noise_in_the_pauses_drops_by_more_than_10_db_and_the_voice_stays(take, kind):
    clean, pauses = take
    before = noisy(take, kind)
    after = voice.clean(before)
    assert len(after) == len(before)
    assert room_under_voice(after, take) - room_under_voice(before, take) >= 10
    speech = ~pauses & (np.abs(clean) > 0.01)
    assert np.corrcoef(after[speech], clean[speech])[0, 1] > 0.85


def test_the_noise_is_lowered_not_cut_to_dead_silence(take):
    before = noisy(take, "fruscio")
    drop = room_under_voice(voice.clean(before), take) - room_under_voice(before, take)
    assert voice.NOISE_FLOOR_DB - 6 <= drop <= voice.NOISE_FLOOR_DB + 3      # the compressor eats a little of it


def test_the_clean_voice_does_not_move_in_time(take):
    clean, _ = take
    after = voice.clean(noisy(take, "ventola"))
    seg = slice(SR, 4 * SR)
    lags = range(-240, 241)
    best = max(lags, key=lambda k: float(np.dot(clean[seg], np.roll(after, -k)[seg])))
    assert abs(best) <= 2                                   # under 0.05 ms: the lips stay on the words


def test_mains_hum_is_found_and_only_hum(take):
    assert {50, 150} <= set(voice.hum(noisy(take, "ronzio")))
    assert voice.hum(noisy(take, "ventola")) == [] and voice.hum(noisy(take, "fruscio")) == []
    assert voice.hum(take[0]) == []                                         # the voice alone has no hum


def test_the_hum_drops_like_any_other_noise(take):
    before = noisy(take, "ronzio")
    assert room_under_voice(voice.clean(before), take) - room_under_voice(before, take) >= 20


def test_the_compression_is_light_and_a_quiet_mic_gets_the_same_voice():
    """The voice at full level, then 10 dB quieter: after the chain the gap shrinks by a few dB, and a mic 20 dB
    quieter (the model would take its voice for noise) comes out the same."""
    speech = load(FIXTURES / "speech_it.opus")
    x = np.concatenate([speech, speech * 10 ** (-10 / 20)]).astype(np.float32) * 0.25 / np.abs(speech).max()
    n = len(speech)
    loud, quiet = voice.clean(x), voice.clean(x * 0.1)
    gap = rms_db(loud[:n]) - rms_db(loud[n:])
    assert 6.5 <= gap <= 8.5
    assert rms_db(quiet) == pytest.approx(rms_db(loud), abs=0.5)


def test_the_model_is_the_pinned_one():
    for path, sha in zip(voice.model_paths(download=False), voice.MODEL_FILES.values()):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == sha


def test_a_missing_model_says_how_to_get_it(tmp_path):
    with pytest.raises(RenderError, match="setup.sh"):
        voice.model_paths(download=False, cache_dir=tmp_path / "vuota")


@pytest.fixture(scope="module")
def noisy_source(tmp_path_factory, take):
    folder = tmp_path_factory.mktemp("voce")
    sound = noisy(take, "ventola", snr_db=8)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    str(folder / "voce.wav")], input=sound.tobytes(), check=True)
    make_take(folder / "sorgente.mp4", folder / "voce.wav", size=(720, 1280))
    write_transcript(folder, [[1.2, 1.6, "ciao"], [3.0, 3.5, "oggi"], [6.0, 6.6, "minuto"]])
    return folder


def rendered_noise(folder, name, **fields):
    """Render the whole noisy take; how far the room in the first pause sits under the voice (dB)."""
    recipe = write_recipe(folder, name=f"{name}.json", id=name, segments=[[0.0, 9.0]], transcript="parole.json",
                          layout="center", **fields)
    r = render(recipe, cwd=folder)
    assert r.returncode == 0, r.stdout + r.stderr
    clip = folder / "out" / name / f"{name}.mp4"
    sound = load(clip)
    return clip, rms_db(sound[int(1.5 * SR):int(7.5 * SR)]) - rms_db(sound[int(0.1 * SR):int(0.8 * SR)])


def test_a_clean_voice_clip_has_much_less_room_and_is_levelled(noisy_source):
    _, focus = rendered_noise(noisy_source, "fuoco")
    clip, clean = rendered_noise(noisy_source, "pulita", voice="clean")
    assert clean - focus >= 10
    lufs, peak = loudness(clip)
    assert lufs == pytest.approx(-14, abs=1) and peak <= -1


def test_the_profile_turns_the_clean_voice_on_and_the_recipe_can_turn_it_off(tmp_path):
    from content_engine.recipe import load_recipe
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "io.json").write_text(json.dumps({"name": "Io", "voice": "clean"}))
    base = {"id": "a", "source": "s.mp4", "rights": "proprio", "segments": [[0, 1]], "profile": "io"}
    (tmp_path / "a.json").write_text(json.dumps(base))
    assert load_recipe(tmp_path / "a.json").voice == "clean"
    (tmp_path / "b.json").write_text(json.dumps({**base, "voice": "focus"}))
    assert load_recipe(tmp_path / "b.json").voice == "focus"
    (tmp_path / "c.json").write_text(json.dumps({**{k: v for k, v in base.items() if k != "profile"},
                                                  "voice": "pulita"}))
    with pytest.raises(RecipeError, match="clean"):
        load_recipe(tmp_path / "c.json")
