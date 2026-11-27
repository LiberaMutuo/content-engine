"""The Trascrizione: every word of the Sorgente with its start and end time, in the video's language."""
import json
import os
import subprocess
from pathlib import Path

DEFAULT_MODEL = "small"


def _load_audio(path):
    """16 kHz mono float32 samples, decoded by ffmpeg (faster-whisper's own decoder breaks with newer PyAV)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000",
                          "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def transcribe(media, language=None, model=None):
    """Transcribe `media` on CPU. `language` forces the language when detection gets it wrong.
    The model comes from `model`, else $CONTENT_ENGINE_WHISPER_MODEL, else "small"."""
    from faster_whisper import WhisperModel
    name = model or os.environ.get("CONTENT_ENGINE_WHISPER_MODEL") or DEFAULT_MODEL
    whisper = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    segments, info = whisper.transcribe(_load_audio(media), language=language, word_timestamps=True,
                                        vad_filter=True, beam_size=1)
    words = [[round(w.start, 3), round(w.end, 3), w.word.strip()]
             for seg in segments for w in (seg.words or []) if w.word.strip()]
    return {"language": info.language, "model": name, "words": words}


def load_transcript(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):          # bare word list, as in wastedclips-studio
        data = {"language": None, "words": data}
    return data


def transcript_for(source, cache, language=None):
    """The Trascrizione of `source`, read from `cache` when it matches, otherwise transcribed and saved there."""
    cache = Path(cache)
    if cache.is_file():
        data = load_transcript(cache)
        if language is None or data.get("language") == language:
            return data
    data = transcribe(source, language=language)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data
