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


def silence_then_speech(path):
    """3 s of silence, then 7 s of speech (the espeak fixture)."""
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=3",
                    "-i", str(FIXTURES / "speech_en.opus"), "-filter_complex",
                    "[1:a]aresample=48000,aformat=channel_layouts=stereo[s];[0:a][s]concat=n=2:v=0:a=1[a]",
                    "-map", "[a]", "-c:a", "pcm_s16le", str(path)], check=True)
    return path


def test_effects_go_down_while_someone_talks(tmp_path):
    src = silence_then_speech(tmp_path / "src.wav")
    timeline = Timeline([[0.0, 10.0]])
    inputs = [(src, 0.0, 0.0, 10.0)]
    hits = [sfx.Sound("boom", 1.0, 0.85), sfx.Sound("boom", 5.0, 0.85)]     # no voice / voice
    audio.mix(inputs, timeline, tmp_path / "with.wav", sounds=hits)
    audio.mix(inputs, timeline, tmp_path / "without.wav")
    effects = decode(tmp_path / "with.wav") - decode(tmp_path / "without.wav")
    alone, under_voice = db(window(effects, 1.0, 1.6)), db(window(effects, 5.0, 5.6))
    assert alone - under_voice >= 4.0, (alone, under_voice)


def test_the_whoosh_is_quieter_than_every_other_effect(tmp_path):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=9",
                    "-c:a", "pcm_s16le", str(tmp_path / "quiet.wav")], check=True)
    sounds = sfx.pack_events("meme", punches=[(1.0, 1.5)], payoffs=[3.0], end_cue=4.5)
    sounds += sfx.pack_events("cinematic", punches=[], payoffs=[7.5], end_cue=None)
    assert {s.name for s in sounds} == {"pop", "whoosh", "boom", "ding", "riser"}
    audio.mix([(tmp_path / "quiet.wav", 0.0, 0.0, 9.0)], Timeline([[0.0, 9.0]]), tmp_path / "fx.wav", sounds=sounds,
              voice_focus=False)
    mix = decode(tmp_path / "fx.wav")
    starts = sorted(s.at for s in sounds)
    levels = {}
    for s in sounds:                       # each sound measured alone: up to its end or the next sound
        end = min([s.at + sfx.length(s.name)] + [t for t in starts if t > s.at + 0.01])
        levels.setdefault(s.name, []).append(20 * np.log10(np.abs(window(mix, s.at, end)).max() + 1e-9))
    whoosh = max(levels.pop("whoosh"))
    assert all(whoosh < min(other) - 1.0 for other in levels.values()), (whoosh, levels)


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
