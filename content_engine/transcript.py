"""The Trascrizione: every word of the Sorgente with its start and end time, in the video's language."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from content_engine.errors import RecipeError, RenderError

SHORT_MODEL = "small"           # better words, for Sorgenti up to LONG_SOURCE
LONG_MODEL = "base"             # ~3x faster on CPU, for lives and long podcasts
LONG_SOURCE = 30 * 60
CHUNK = 20 * 60                 # long audio is transcribed 20 minutes at a time: memory stays flat
UNSURE_LANGUAGE = 0.6
CACHE_DIR = Path("work") / "transcripts"


def explicit_model():
    """The model forced with $CONTENT_ENGINE_WHISPER_MODEL, or None."""
    return os.environ.get("CONTENT_ENGINE_WHISPER_MODEL") or None


def model_for(duration):
    return explicit_model() or (LONG_MODEL if duration > LONG_SOURCE else SHORT_MODEL)


def _load_audio(path, start=0.0, length=None):
    """16 kHz mono float32 samples, decoded by ffmpeg (faster-whisper's own decoder breaks with newer PyAV)."""
    import numpy as np
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", f"{start:.3f}"]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-i", str(path), "-vn", "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RenderError(f"non riesco a leggere l'audio di {Path(path).name} per trascriverlo")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def _audio_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise RenderError(f"non riesco a leggere la durata di {Path(path).name}")


def transcribe(media, language=None, progress=None):
    """Transcribe `media` on CPU, 20 minutes at a time. The language is detected on the first piece (unless
    `language` forces it) and kept for the others. `progress(done_s, total_s)` is called after each piece."""
    from faster_whisper import WhisperModel
    total = _audio_duration(media)
    name = model_for(total)
    whisper = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    words, detected, probability, start = [], language, None, 0.0
    while start < total:
        segments, info = whisper.transcribe(_load_audio(media, start, CHUNK), language=detected,
                                            word_timestamps=True, vad_filter=True, beam_size=1)
        words += [[round(start + w.start, 3), round(start + w.end, 3), w.word.strip()]
                  for seg in segments for w in (seg.words or []) if w.word.strip()]
        if probability is None:
            detected, probability = info.language, info.language_probability
        start += CHUNK
        if progress:
            progress(min(start, total), total)
    return {"language": detected, "language_probability": round(probability or 0.0, 3), "model": name,
            "words": words}


def print_progress(done, total):
    if total > CHUNK:
        print(f"trascrizione: {done / 60:.0f}/{total / 60:.0f} min", file=sys.stderr, flush=True)


def language_notice(transcript, forced):
    """A line for Bogdan when the detected language is unsure and nobody forced it, else None."""
    p = transcript.get("language_probability")
    if forced or p is None or p >= UNSURE_LANGUAGE:
        return None
    return (f"lingua incerta: rilevato \"{transcript['language']}\" al {p:.0%}. Se è sbagliata, forzala: "
            f"--lingua it nella shortlist, \"language\": \"it\" nella ricetta.")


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


def cache_path(source):
    """One cache file per Sorgente, shared by every Clip and by the Shortlist made from it."""
    source = Path(source).resolve()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", source.stem)[:40] or "sorgente"
    return CACHE_DIR / f"{slug}-{hashlib.sha1(str(source).encode()).hexdigest()[:8]}.json"


def _cache_key(source, language):
    stat = Path(source).stat()
    return {"source": str(Path(source).resolve()), "size": stat.st_size, "mtime": stat.st_mtime_ns,
            "forced_language": language}


def transcript_for(source, language=None, progress=print_progress):
    """The Trascrizione of `source`, from the cache when it was made from the same file with the same forced
    language (and with the model forced by $CONTENT_ENGINE_WHISPER_MODEL, if any); otherwise made and saved."""
    cache, key = cache_path(source), _cache_key(source, language)
    if cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("key") == key and explicit_model() in (None, data.get("model")):
                return data
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
    data = {**transcribe(source, language=language, progress=progress), "key": key}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data
