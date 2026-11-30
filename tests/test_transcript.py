"""When the language detection is unsure, Bogdan is told how to force it."""
from content_engine.transcript import language_notice


def test_an_unsure_detection_tells_how_to_force_the_language():
    note = language_notice({"language": "la", "language_probability": 0.35}, forced=None)
    assert note and "la" in note and "language" in note


def test_a_sure_or_forced_language_needs_no_notice():
    assert language_notice({"language": "it", "language_probability": 0.97}, forced=None) is None
    assert language_notice({"language": "la", "language_probability": 0.35}, forced="it") is None


# --- chunked transcription, in-process with the small "base" model ---------------------------------------
import json
import subprocess
from pathlib import Path

import pytest

from content_engine import transcript as tr

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def base_model(monkeypatch):
    monkeypatch.setenv("CONTENT_ENGINE_WHISPER_MODEL", "base")


def audio(path, *parts):
    """Concatenate ("silence", seconds) and fixture names into one wav."""
    inputs, labels = [], []
    for k, part in enumerate(parts):
        if isinstance(part, tuple):
            inputs += ["-f", "lavfi", "-i", f"anullsrc=r=16000:cl=mono:d={part[1]}"]
        else:
            inputs += ["-i", str(FIXTURES / part)]
        labels.append(f"[{k}:a]aresample=16000,aformat=channel_layouts=mono[a{k}]")
    graph = ";".join(labels) + ";" + "".join(f"[a{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, str(path)], check=True)
    return path


def test_a_silent_first_piece_does_not_decide_the_language(tmp_path, monkeypatch, base_model):
    monkeypatch.setattr(tr, "CHUNK", 6.0)
    monkeypatch.setattr(tr, "OVERLAP", 2.0)
    result = tr.transcribe(audio(tmp_path / "a.wav", ("silence", 9.0), "speech_it.opus"))
    assert result["language"] == "it"
    assert "tutti" in " ".join(w[2] for w in result["words"]).lower()


def test_words_at_piece_borders_are_neither_lost_nor_doubled(tmp_path, monkeypatch, base_model):
    src = audio(tmp_path / "b.wav", "speech_it.opus", "speech_it.opus")
    whole = tr.transcribe(src, language="it")["words"]
    monkeypatch.setattr(tr, "CHUNK", 3.5)
    monkeypatch.setattr(tr, "OVERLAP", 2.0)
    pieces = tr.transcribe(src, language="it")["words"]
    starts = [w[0] for w in pieces]
    assert starts == sorted(starts) and len(set(starts)) == len(starts)
    assert abs(len(pieces) - len(whole)) <= 4
    text = " ".join(w[2] for w in pieces).lower()
    assert text.count("tutti") == 2 and text.count("minuto") == 2


def test_long_sources_switch_to_the_faster_model_unless_one_is_forced(monkeypatch):
    monkeypatch.delenv("CONTENT_ENGINE_WHISPER_MODEL", raising=False)
    assert tr.model_for(10 * 60) == tr.SHORT_MODEL
    assert tr.model_for(3 * 3600) == tr.LONG_MODEL
    monkeypatch.setenv("CONTENT_ENGINE_WHISPER_MODEL", "tiny")
    assert tr.model_for(3 * 3600) == "tiny"


def test_segments_alone_are_transcribed_in_source_time(tmp_path, base_model):
    src = audio(tmp_path / "c.wav", ("silence", 20.0), "speech_it.opus", ("silence", 20.0))
    words = tr.transcribe_parts([(src, 0.0, 20.0, 27.5)], language="it")["words"]
    assert words and all(19.0 <= w[0] and w[1] <= 28.5 for w in words)
    assert "tutti" in " ".join(w[2] for w in words).lower()


def test_a_forced_language_transcript_is_reused_when_no_language_is_asked(tmp_path, monkeypatch, base_model):
    monkeypatch.chdir(tmp_path)
    src = audio(tmp_path / "d.wav", "speech_it.opus")
    forced = tr.transcript_for(src, language="it")
    cache = list((tmp_path / "work" / "transcripts").glob("*.json"))
    before = [p.stat().st_mtime_ns for p in cache]
    assert tr.transcript_for(src) == forced
    assert [p.stat().st_mtime_ns for p in (tmp_path / "work" / "transcripts").glob("*.json")] == before


class _FakeWord:
    def __init__(self, start, end, word):
        self.start, self.end, self.word = start, end, word


class _FakeInfo:
    def __init__(self, language="it", p=0.95):
        self.language, self.language_probability = language, p


def fake_whisper(monkeypatch, words_at):
    """A Whisper that 'hears' the absolute words returned by words_at(heard_from, heard_to)."""
    import faster_whisper
    import numpy as np

    class Clip(np.ndarray):
        pass

    def load(path, start=0.0, length=None):
        a = np.zeros(16000, dtype=np.float32).view(Clip)
        a.heard = (max(0.0, start), max(0.0, start) + (length or 0))
        return a

    class Model:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, audio, **k):
            frm, to = audio.heard
            ws = [_FakeWord(s - frm, e - frm, t) for s, e, t in words_at(frm, to)]
            seg = type("Seg", (), {"words": ws})
            return [seg], _FakeInfo()

    monkeypatch.setattr(tr, "_load_audio", load)
    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)


@pytest.mark.parametrize("first, second", [(1199.95, 1200.05), (1200.05, 1199.95)])
def test_a_word_timed_differently_by_two_pieces_appears_once(monkeypatch, first, second):
    # the piece before the border hears the word at `first`, the piece after it at `second`
    def words_at(frm, to):
        t = first if frm < 1190 else second
        return [[t, t + 0.4, "ciao"]] if frm <= t <= to else []
    fake_whisper(monkeypatch, words_at)
    words = tr._transcribe_spans([("x", 0.0, 0.0, 1200.0), ("x", 0.0, 1200.0, 2400.0)], None, "base")["words"]
    assert [w[2] for w in words] == ["ciao"]


def test_a_forced_language_beats_an_earlier_automatic_one(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "v.wav"
    src.write_bytes(b"x")
    key_auto, key_it = tr._cache_key(src, None), tr._cache_key(src, "it")
    tr.CACHE_DIR.mkdir(parents=True)
    tr.cache_path(src, None).write_text(json.dumps({"key": key_auto, "language": "la", "words": []}))
    tr.cache_path(src, "it").write_text(json.dumps({"key": key_it, "language": "it", "words": []}))
    import os
    os.utime(tr.cache_path(src, "it"), (1, 1))          # the forced one is even the older file
    assert tr.cached_transcript(src)["language"] == "it"


@pytest.mark.parametrize("code", ["pt-BR", "IT", "italiano", "xx"])
def test_an_unknown_language_code_is_refused_with_a_plain_message(code):
    from content_engine.errors import RecipeError
    with pytest.raises(RecipeError, match="lingua"):
        tr.check_language(code)


# --- word by word, as said: the Trascrizione of a girato (ticket 13) --------------------------------------
from tests.media import make_speech


def test_verbatim_words_keep_the_restart_and_never_fall_into_the_silence(tmp_path):
    # "Ciao a tutti! Oggi vi mostro come..." [1.6 s] "Ciao a tutti!" [1.5 s] "Oggi vi mostro ... minuto." [1 s]
    src = make_speech(tmp_path / "take.wav", ("speech_it.opus", 0, 2.5), 1.6, ("speech_it.opus", 0, 0.9), 1.5,
                      ("speech_it.opus", 1.1, None), 1.0)
    result = tr.transcribe_verbatim(src, language="it")
    assert result["language"] == "it"
    text = " ".join(w[2] for w in result["words"]).lower()     # the robot voice: "oggi" is sometimes "ogni"
    assert text.count("ciao") == 2 and text.count("mostro") == 2 and "minuto" in text
    for a, b, word in result["words"]:
        for s, e in ((2.5, 4.1), (5.0, 6.5)):                   # the silences, with the VAD's little padding
            assert b <= s + 0.2 or a >= e - 0.2, (word, a, b)
    assert result["unheard"] == []
