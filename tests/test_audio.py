"""The Clip's sound: voice in front, our own effects ducked under the voice, the whoosh quieter than the rest.
Tested at the audio-mix seam on synthetic sources: the effects' share of the mix is the mix minus the same mix
without effects (every step is deterministic)."""
import subprocess
from pathlib import Path

import numpy as np
import pytest

from content_engine import audio, sfx
from content_engine.timeline import Timeline

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SR = 48000


def decode(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le",
                          "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)


def window(x, a, b):
    return x[int(a * SR):int(b * SR)]


def silence_then_speech(path, gain_db=0):
    """3 s of silence, then 7 s of speech (the espeak fixture), `gain_db` louder or quieter."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=3",
                    "-i", str(FIXTURES / "speech_en.opus"), "-filter_complex",
                    f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain_db}dB[s];"
                    "[0:a][s]concat=n=2:v=0:a=1[a]", "-map", "[a]", "-c:a", "pcm_s16le", str(path)], check=True)
    return path


def noise_then_speech(path):
    """3 s of loud game-like noise (no voice), then 7 s of speech."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "anoisesrc=r=48000:a=0.1:c=pink:d=3,aformat=channel_layouts=stereo",
                    "-i", str(FIXTURES / "speech_en.opus"), "-filter_complex",
                    "[1:a]aresample=48000,aformat=channel_layouts=stereo[s];[0:a][s]concat=n=2:v=0:a=1[a]",
                    "-map", "[a]", "-c:a", "pcm_s16le", str(path)], check=True)
    return path


@pytest.mark.parametrize("voice_focus", [True, False])
def test_loud_game_noise_does_not_push_the_effects_down_only_the_voice_does(tmp_path, voice_focus):
    src = noise_then_speech(tmp_path / "src.wav")
    timeline, inputs = Timeline([[0.0, 10.0]]), [(src, 0.0, 0.0, 10.0)]
    hits = [sfx.Sound("boom", 1.0, 0.85), sfx.Sound("boom", 5.0, 0.85)]
    audio.mix(inputs, timeline, tmp_path / "with.wav", sounds=hits, voice_focus=voice_focus)
    audio.mix(inputs, timeline, tmp_path / "without.wav", voice_focus=voice_focus)
    effects = decode(tmp_path / "with.wav") - decode(tmp_path / "without.wav")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=10",
                    "-c:a", "pcm_s16le", str(tmp_path / "quiet.wav")], check=True)
    audio.mix([(tmp_path / "quiet.wav", 0.0, 0.0, 10.0)], timeline, tmp_path / "alone.wav", sounds=hits,
              voice_focus=voice_focus)
    clean = decode(tmp_path / "alone.wav")
    over_noise = db(window(effects, 1.0, 1.6)) - db(window(clean, 1.0, 1.6))
    under_voice = db(window(effects, 5.0, 5.6)) - db(window(clean, 5.0, 5.6))
    assert over_noise > -2.0, over_noise                 # the game's noise is not a voice
    assert under_voice < -4.0, under_voice


@pytest.mark.parametrize("gain_db", [0, -12])          # -12 dB: a quiet microphone
def test_effects_go_down_while_someone_talks(tmp_path, gain_db):
    src = silence_then_speech(tmp_path / "src.wav", gain_db)
    timeline = Timeline([[0.0, 10.0]])
    inputs = [(src, 0.0, 0.0, 10.0)]
    hits = [sfx.Sound("boom", 1.0, 0.85), sfx.Sound("boom", 5.0, 0.85)]     # no voice / voice
    audio.mix(inputs, timeline, tmp_path / "with.wav", sounds=hits)
    audio.mix(inputs, timeline, tmp_path / "without.wav")
    effects = decode(tmp_path / "with.wav") - decode(tmp_path / "without.wav")
    alone, under_voice = db(window(effects, 1.0, 1.6)), db(window(effects, 5.0, 5.6))
    assert alone - under_voice >= 6.0, (alone, under_voice)


def momentary(path):
    """ffmpeg's momentary loudness (K-weighted, 400 ms) of every audio frame, in LUFS."""
    import re
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
                          "ebur128=metadata=1,ametadata=print:key=lavfi.r128.M", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return [float(m) for m in re.findall(r"lavfi\.r128\.M=(-?[\d.]+)", err)]


@pytest.mark.parametrize("pack, punch, others", [
    ("meme", (1.0, 1.5), {"pop": 0.05, "boom": 3.0, "ding": 5.5}),
    ("cinematic", (1.0, 1.5), {"riser": 7.5, "boom": 7.5}),
    ("light", (1.0, 1.5), {}),
])
def test_the_whoosh_sounds_quieter_than_every_other_effect_of_its_pack(tmp_path, pack, punch, others):
    """Measured as people hear it: ffmpeg's momentary loudness, the loudest 400 ms of each sound alone."""
    def alone(sounds, name):
        out = tmp_path / f"{name}.wav"
        audio.mix([(tmp_path / "quiet.wav", 0.0, 0.0, 9.0)], Timeline([[0.0, 9.0]]), out, sounds=sounds,
                  voice_focus=False)
        return max(momentary(out))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=9",
                    "-c:a", "pcm_s16le", str(tmp_path / "quiet.wav")], check=True)
    sounds = sfx.pack_events(pack, punches=[punch], payoffs=[others.get("boom", 7.5)], end_cue=others.get("ding"))
    whoosh = alone([s for s in sounds if s.name == "whoosh"], "whoosh")
    card = alone(sfx.card_sounds([{"at": 2.0, "dur": 1.0}]), "card")        # the whoosh of a time-skip card
    for name in {s.name for s in sounds} - {"whoosh"}:
        other = alone([s for s in sounds if s.name == name], name)
        assert whoosh < other - 1.0 and card < other - 1.0, name


def test_sped_up_segments_shorten_the_sound_too(tmp_path):
    src = silence_then_speech(tmp_path / "src.wav")
    timeline = Timeline([[0.0, 3.0], [3.0, 7.0, 1.6]])
    audio.mix([(src, 0.0, 0.0, 3.0), (src, 0.0, 3.0, 7.0)], timeline, tmp_path / "fast.wav")
    assert len(decode(tmp_path / "fast.wav")) / SR == pytest.approx(timeline.duration, abs=0.05)


def test_our_sounds_are_made_by_the_engine_the_same_every_time(tmp_path):
    for name in sfx.NAMES:
        a, b = sfx.sound_file(name, tmp_path / "a"), sfx.sound_file(name, tmp_path / "b")
        assert a.read_bytes() == b.read_bytes()
        assert 0.1 < sfx.length(name) < 2.0


def test_no_audio_file_of_others_is_in_the_repository():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    audio_files = [f for f in tracked if f.rsplit(".", 1)[-1].lower() in
                   {"wav", "mp3", "m4a", "aac", "ogg", "opus", "flac", "aiff", "wma"}]
    assert all(f.startswith("tests/fixtures/") for f in audio_files), audio_files
