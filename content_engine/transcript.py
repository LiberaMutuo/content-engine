"""The Trascrizione: every word of the Sorgente with its start and end time, in the video's language."""
import json
import os
import subprocess
from pathlib import Path

from content_engine.errors import RecipeError, RenderError

DEFAULT_MODEL = "small"
UNSURE_LANGUAGE = 0.6


def model_name():
    """$CONTENT_ENGINE_WHISPER_MODEL, else "small" ("base" is faster for long lives)."""
    return os.environ.get("CONTENT_ENGINE_WHISPER_MODEL") or DEFAULT_MODEL


def _load_audio(path):
    """16 kHz mono float32 samples, decoded by ffmpeg (faster-whisper's own decoder breaks with newer PyAV)."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000",
                        "-"], capture_output=True)
    if r.returncode != 0:
        raise RenderError(f"non riesco a leggere l'audio di {Path(path).name} per trascriverlo")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def transcribe(media, language=None):
    """Transcribe `media` on CPU. `language` forces the language when detection gets it wrong."""
    from faster_whisper import WhisperModel
    name = model_name()
    whisper = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    segments, info = whisper.transcribe(_load_audio(media), language=language, word_timestamps=True,
                                        vad_filter=True, beam_size=1)
    words = [[round(w.start, 3), round(w.end, 3), w.word.strip()]
             for seg in segments for w in (seg.words or []) if w.word.strip()]
    return {"language": info.language, "language_probability": round(info.language_probability, 3),
            "model": name, "words": words}


def language_notice(transcript, forced):
    """A line for Bogdan when the detected language is unsure and nobody forced it, else None."""
    p = transcript.get("language_probability")
    if forced or p is None or p >= UNSURE_LANGUAGE:
        return None
    return (f"lingua incerta: rilevato \"{transcript['language']}\" al {p:.0%}. Se è sbagliata, "
            f"metti \"language\" nella ricetta (es. \"it\") e rimonta.")


def load_transcript(path):
    """A ready-made Trascrizione: {"language", "words": [[start, end, text], ...]} or a bare word list."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RecipeError(f"trascrizione non trovata: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RecipeError(f"la trascrizione {Path(path).name} non è un JSON valido: {e}")
    if isinstance(data, list):          # bare word list, as in wastedclips-studio
        data = {"language": None, "words": data}
    words = data.get("words") if isinstance(data, dict) else None
    if not isinstance(words, list) or not all(isinstance(w, list) and len(w) == 3 for w in words):
        raise RecipeError(f"la trascrizione {Path(path).name} deve avere \"words\": [[inizio, fine, parola], ...]")
    return data


def _cache_key(source, language):
    stat = Path(source).stat()
    return {"source": str(Path(source).resolve()), "size": stat.st_size, "mtime": stat.st_mtime_ns,
            "model": model_name(), "forced_language": language}


def transcript_for(source, cache, language=None):
    """The Trascrizione of `source`, read from `cache` when it was made from the same file, model and language;
    otherwise transcribed again and saved there."""
    cache, key = Path(cache), _cache_key(source, language)
    if cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("key") == key:
                return data
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
    data = {**transcribe(source, language=language), "key": key}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data
