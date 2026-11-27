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
    words = tr.transcribe_segments(src, [[20.0, 27.5]], language="it")["words"]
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
