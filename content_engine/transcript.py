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
BORDER = 1.0                    # each piece keeps words starting up to this far past its borders; doubles are dropped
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


def check_language(code):
    """`code` if Whisper knows it (two lowercase letters: it, en, ro, es...), else a plain error."""
    from faster_whisper.tokenizer import _LANGUAGE_CODES
    if code not in _LANGUAGE_CODES:
        raise RecipeError(f"lingua sconosciuta: {code!r}. Usa il codice minuscolo di Whisper: it, en, ro, es, pt...")
    return code


def _audio_seconds(path):
    s = streams(path)
    if s.audio is None:
        raise RenderError(f"{Path(path).name} non ha audio da trascrivere")
    return s.audio


def _transcribe_spans(spans, language, model, progress=None):
    """Transcribe each span `(media, offset, keep_from, keep_to)`: the file `media` holds the Sorgente from the
    time `offset`; keep_from/keep_to are Sorgente times. Each span is heard with OVERLAP seconds around it and
    keeps the words that start inside it (plus a small border, doubles dropped). The language is fixed by the
    first span with LOCK_WORDS words detected with confidence (a silent intro or music does not decide it);
    `language` forces it from the start."""
    from faster_whisper import WhisperModel
    whisper = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    words, locked, locked_p, fallback = [], language, None, (-1, None, 0.0)
    for media, offset, keep_from, keep_to in spans:
        heard_from = max(offset, keep_from - OVERLAP)
        segments, info = whisper.transcribe(_load_audio(media, heard_from - offset, keep_to + OVERLAP - heard_from),
                                            language=locked, word_timestamps=True, vad_filter=True, beam_size=1)
        piece = [[round(heard_from + w.start, 3), round(heard_from + w.end, 3), w.word.strip()]
                 for seg in segments for w in (seg.words or []) if w.word.strip()]
        # two pieces may time the same border word a little differently: keep a margin on both sides,
        # then drop any word that starts before the previous kept word has ended
        piece = [w for w in piece if keep_from - BORDER <= w[0] < keep_to + BORDER]
        for w in piece:
            if not words or w[0] > words[-1][1] - 0.15:
                words.append(w)
        if locked is None:
            if len(piece) > fallback[0]:
                fallback = (len(piece), info.language, info.language_probability)
            if len(piece) >= LOCK_WORDS and info.language_probability >= UNSURE_LANGUAGE:
                locked, locked_p = info.language, info.language_probability
        if progress:
            progress(keep_to, spans[-1][3])
    if language:
        locked_p = 1.0
    final_language, p = (locked, locked_p) if locked else fallback[1:]     # never sure: the piece with most words
    return {"language": final_language, "language_probability": round(float(p or 0.0), 3), "model": model,
            "words": words}


SAMPLE_RATE = 16000
# The start of a talk as people say it. Given as the prompt, it makes Whisper write what is said, hesitations and
# restarts too, instead of the cleaned-up text it was trained on (which drops a phrase said twice).
VERBATIM = {
    "it": "Ehm, allora, oggi vi... oggi vi mostro, cioè, vi mostro come, ehm, come si fa.",
    "en": "Um, so, today I... today I'll show you, I mean, show you how, uh, how it's done.",
}
STRETCH_SILENCE_MS = 500        # a silence this long ends a stretch of speech
STRETCH_PAD_MS = 150            # what the VAD keeps around a stretch
STRETCH_MAX = 25                # seconds: a longer stretch is split


def transcribe_verbatim(media, language=None, progress=None):
    """The Trascrizione of a girato, word by word as said (docs/adr/0009). Each stretch of speech the VAD finds
    is heard on its own: a phrase said twice is written twice, and no word falls into the silence around it.
    Stretches with sound but no words come back as `unheard` [[start, end]], so the Taglio never drops them
    without saying so."""
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    audio = _load_audio(media)
    total = len(audio) / SAMPLE_RATE
    model = model_for(total)
    whisper = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 2)
    probability = 1.0
    if language is None:
        language, probability, _ = whisper.detect_language(audio, vad_filter=True)
    stretches = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=STRETCH_SILENCE_MS,
                                                        speech_pad_ms=STRETCH_PAD_MS, max_speech_duration_s=STRETCH_MAX))
    words, unheard = [], []
    for s in stretches:
        a, b = s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE
        segments, _ = whisper.transcribe(audio[s["start"]:s["end"]], language=language,
                                         initial_prompt=VERBATIM.get(language), condition_on_previous_text=False,
                                         word_timestamps=True, beam_size=5)
        piece = [[round(max(a, a + w.start), 3), round(min(b, a + w.end), 3), w.word.strip()]
                 for seg in segments for w in (seg.words or []) if w.word.strip()]
        if piece:
            words += piece
        else:
            unheard.append([round(a, 3), round(b, 3)])
        if progress:
            progress(b, total)
    return {"language": language, "language_probability": round(float(probability), 3), "model": model,
            "words": words, "unheard": unheard}


def transcribe(media, language=None, progress=None):
    """Transcribe the whole of `media` on CPU, 20 minutes at a time. `progress(done_s, total_s)` after each piece."""
    total = _audio_seconds(media)
    cuts = [k * CHUNK for k in range(int(total // CHUNK) + 1)] + [total]
    spans = [(media, 0.0, a, b if b < total else total + 1.0) for a, b in zip(cuts, cuts[1:]) if b > a]
    return _transcribe_spans(spans, language, model_for(total), progress)


def transcribe_parts(parts, language=None):
    """Only the Segmenti of a Clip, with the better model: for long Sorgenti, where the whole Trascrizione
    uses the faster one. `parts` are `(media, offset, a, b)`: the Segmento a..b (Sorgente time) is inside the
    file `media`, which starts at Sorgente time `offset` (the file itself with 0, or an HD section).
    Words starting up to 1 s outside a Segmento are kept too; parts of one file that touch are joined."""
    spans = []
    for media, offset, a, b in sorted(parts, key=lambda p: p[2]):
        a, b = max(offset, a - 1.0), b + 1.0
        if spans and spans[-1][0] == media and a <= spans[-1][3]:
            spans[-1] = (media, offset, spans[-1][2], max(spans[-1][3], b))
        else:
            spans.append((media, offset, a, b))
    return _transcribe_spans(spans, language, explicit_model() or SHORT_MODEL)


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
    """The cached Trascrizione of `source` for `language`, or None. With no language asked, one made with a
    forced language wins over the automatic one (forcing was a correction), the newest first."""
    if language:
        return _read_cache(cache_path(source, language), _cache_key(source, language))
    stem = _cache_stem(source)
    forced = sorted((p for p in CACHE_DIR.glob(f"{stem}-*.json") if p.stem != f"{stem}-auto"),
                    key=lambda p: p.stat().st_mtime, reverse=True)
    for path in forced:
        data = _read_cache(path, _cache_key(source, path.stem[len(stem) + 1:]))
        if data:
            return data
    return _read_cache(cache_path(source, None), _cache_key(source, None))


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
