"""The Trascrizione: every word of the Sorgente with its start and end time, in the video's language."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from content_engine.errors import RecipeError, RenderError
from content_engine.ids import slug
from content_engine.media import streams

SHORT_MODEL = "small"           # better words: Sorgenti up to LONG_SOURCE, and the Segmenti of every Clip
LONG_MODEL = "base"             # 2.6x faster on CPU (10 min of live: 34 s vs 89 s), for lives and long podcasts
LONG_SOURCE = 30 * 60
CHUNK = 20 * 60                 # long audio goes 20 minutes at a time: memory stays flat
OVERLAP = 10.0                  # each piece hears this much past its borders, so border words keep their context
LOCK_WORDS = 15                 # the language is fixed by the first piece with this many words, detected surely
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
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", f"{max(0.0, start):.3f}"]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-i", str(path), "-vn", "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RenderError(f"non riesco a leggere l'audio di {Path(path).name} per trascriverlo")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def _audio_seconds(path):
    s = streams(path)
    if s.audio is None:
        raise RenderError(f"{Path(path).name} non ha audio da trascrivere")
    return s.audio


def _transcribe_spans(media, spans, language, model, progress=None):
    """Transcribe each `(keep_from, keep_to)` span of `media`, hearing OVERLAP seconds around it, and keep the
    words that start inside the span. The language is fixed by the first span with LOCK_WORDS words detected
    with confidence (a silent intro or music does not decide it); `language` forces it from the start."""
    from faster_whisper import WhisperModel
    whisper = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    words, locked, locked_p, best = [], language, None, (None, 0.0)
    for keep_from, keep_to in spans:
        heard_from = max(0.0, keep_from - OVERLAP)
        segments, info = whisper.transcribe(_load_audio(media, heard_from, keep_to + OVERLAP - heard_from),
                                            language=locked, word_timestamps=True, vad_filter=True, beam_size=1)
        piece = [[round(heard_from + w.start, 3), round(heard_from + w.end, 3), w.word.strip()]
                 for seg in segments for w in (seg.words or []) if w.word.strip()]
        piece = [w for w in piece if keep_from <= w[0] < keep_to]
        if piece and words and piece[0][0] <= words[-1][0]:
            piece = [w for w in piece if w[0] > words[-1][0]]
        words += piece
        if locked is None:
            if info.language_probability > best[1]:
                best = (info.language, info.language_probability)
            if len(piece) >= LOCK_WORDS and info.language_probability >= UNSURE_LANGUAGE:
                locked, locked_p = info.language, info.language_probability
        if progress:
            progress(keep_to, spans[-1][1])
    if language:
        locked_p = 1.0
    final_language, p = (locked, locked_p) if locked else best
    return {"language": final_language, "language_probability": round(float(p or 0.0), 3), "model": model,
            "words": words}


def transcribe(media, language=None, progress=None):
    """Transcribe the whole of `media` on CPU, 20 minutes at a time. `progress(done_s, total_s)` after each piece."""
    total = _audio_seconds(media)
    cuts = [k * CHUNK for k in range(int(total // CHUNK) + 1)] + [total]
    spans = [(a, b if b < total else total + 1.0) for a, b in zip(cuts, cuts[1:]) if b > a]
    return _transcribe_spans(media, spans, language, model_for(total), progress)


def transcribe_segments(media, segments, language=None):
    """Only the Segmenti of a Clip (in Sorgente time), with the better model: for long Sorgenti, where the
    whole Trascrizione uses the faster one. Words starting up to 1 s outside a Segmento are kept too."""
    spans = sorted((max(0.0, a - 1.0), b + 1.0) for a, b in segments)
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return _transcribe_spans(media, merged, language, explicit_model() or SHORT_MODEL)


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


def _cache_stem(source):
    source = Path(source).resolve()
    return f"{slug(source.stem)[:40]}-{hashlib.sha1(str(source).encode()).hexdigest()[:8]}"


def cache_path(source, language=None):
    """One cache file per Sorgente and forced language ("auto" when detected), shared by the Shortlist and
    by every Clip made from that Sorgente."""
    return CACHE_DIR / f"{_cache_stem(source)}-{language or 'auto'}.json"


def _cache_key(source, language):
    stat = Path(source).stat()
    return {"source": str(Path(source).resolve()), "size": stat.st_size, "mtime": stat.st_mtime_ns,
            "forced_language": language}


def _read_cache(path, key):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if data.get("key") == key and explicit_model() in (None, data.get("model")):
        return data
    return None


def cached_transcript(source, language=None):
    """The cached Trascrizione of `source` for `language`, or None. With no language asked, a Trascrizione
    made with a forced language is good too (the newest): forcing it was a correction, not a different video."""
    data = _read_cache(cache_path(source, language), _cache_key(source, language))
    if data or language:
        return data
    forced = sorted(CACHE_DIR.glob(f"{_cache_stem(source)}-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in forced:
        lang = path.stem.rsplit("-", 1)[-1]
        if lang != "auto":
            data = _read_cache(path, _cache_key(source, lang))
            if data:
                return data
    return None


def transcript_for(source, language=None, progress=print_progress):
    """The whole Trascrizione of `source`: from the cache when possible, otherwise made and saved."""
    data = cached_transcript(source, language)
    if data:
        return data
    data = {**transcribe(source, language=language, progress=progress), "key": _cache_key(source, language)}
    path = cache_path(source, language)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data
