"""From a Ricetta to a Clip: cut the Segmenti, crop to 9:16, burn captions and hook, level the audio.
Audio levelling adapted from wastedclips-studio (studio.py: level_fix)."""
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from content_engine import quality, reframe
from content_engine.captions import CAPTION_Y, H, W, clip_words, write_ass
from content_engine.errors import RecipeError, RenderError, SourceError
from content_engine.geometry import FPS
from content_engine.media import frame_size, streams
from content_engine.sources import DEFAULT_MARGIN, NOT_MEASURED, open_source
from content_engine.transcript import (LONG_SOURCE, SHORT_MODEL, UNSURE_LANGUAGE, cached_transcript, explicit_model,
                                      language_notice, load_transcript, transcribe_parts, transcript_for)

TARGET_LUFS = -14.0
LUFS_TOLERANCE = 0.7
MAX_TRUE_PEAK = -1.0
SILENT_LUFS = -60.0
END_SLACK = 0.05            # containers round durations: a Segmento may end this much past the stream


@dataclass
class Rendered:
    clip: Path
    notices: list


def _run(cmd, what, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode < 0:
        raise RenderError(f"ffmpeg è stato fermato dal sistema mentre cercava di {what} "
                          f"(segnale {-r.returncode}): di solito è memoria finita")
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-6:]) or f"codice di uscita {r.returncode}"
        raise RenderError(f"ffmpeg non è riuscito a {what}:\n{tail}")
    return r


def check_segments(segments, s):
    for a, b in segments:
        if b > s.video + END_SLACK:
            raise RecipeError(f"segmento [{a}, {b}] oltre la fine del video del sorgente ({s.video:.2f} s)")
        if s.audio is not None and b > s.audio + END_SLACK:
            raise RecipeError(f"segmento [{a}, {b}] oltre la fine dell'audio del sorgente ({s.audio:.2f} s)")


def measure(path):
    """Integrated loudness (LUFS) and true peak (dBTP) of `path`."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    summary = err[err.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", summary)
    p = re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary)
    return (float(i.group(1)) if i else None), (float(p.group(1)) if p else None)


def _level_ok(lufs, peak):
    return abs(lufs - TARGET_LUFS) <= LUFS_TOLERANCE and peak is not None and peak < MAX_TRUE_PEAK - 0.1


def _encode_final(master, clip, audio_filter=None):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(master), "-map", "0:v", "-map", "0:a", "-c:v", "copy"]
    if audio_filter:
        cmd += ["-af", audio_filter]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(clip)]
    _run(cmd, "salvare la clip")


def level(master, clip, max_tries=6):
    """Write `clip` from `master` (video + uncompressed audio) at -14 LUFS with the true peak under -1 dBTP.
    Every try starts again from the master: the gain grows by what the limiter took, and the limiter ceiling
    drops when AAC overshoot pushes the true peak over the limit. Returns (lufs, peak), or None for silence."""
    lufs, _ = measure(master)
    if lufs is None or lufs <= SILENT_LUFS:
        _encode_final(master, clip)
        return None
    gain, ceiling_db, best = TARGET_LUFS - lufs, -1.5, None
    tmp = clip.with_name(clip.stem + ".try.mp4")
    try:
        for _ in range(max_tries):
            # 4x oversampling lets the limiter see the peaks between samples (true peak)
            _encode_final(master, tmp, f"volume={gain:.2f}dB,aresample=192000,"
                                       f"alimiter=limit={10 ** (ceiling_db / 20):.4f}:attack=1:release=50:level=false,"
                                       "aresample=48000")
            lufs, peak = measure(tmp)
            score = abs(lufs - TARGET_LUFS) + max(0.0, peak - MAX_TRUE_PEAK + 0.1) * 2
            if best is None or score < best[0]:
                tmp.replace(clip)
                best = (score, lufs, peak)
            if _level_ok(lufs, peak):
                break
            if peak >= MAX_TRUE_PEAK - 0.1:
                ceiling_db -= 0.5
            gain += TARGET_LUFS - lufs
    finally:
        tmp.unlink(missing_ok=True)
    return best[1], best[2]


CENTRE_CROP = f"crop=w='min(iw,ih*9/16)':h='min(ih,iw*16/9)',scale={W}:{H},setsar=1,fps={FPS}"


def _master_command(inputs, has_audio, ass_name, master, picture=CENTRE_CROP):
    """One input per Segmento, seeked by ffmpeg: decoding only what each cut needs keeps memory flat even
    when the preview comes from far ahead in the Sorgente. `inputs` are `(file, offset, a, b)`: the Segmento
    a..b (Sorgente time) inside the best-quality file for it (the file itself, or an HD section of a link),
    which starts at Sorgente time `offset`. `picture` turns the joined video into the 1080x1920 frame
    (a centre crop, or a reframing from content_engine.reframe)."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for part, offset, a, b in inputs:
        cmd += ["-ss", f"{a - offset:.3f}", "-to", f"{b - offset:.3f}", "-i", str(part)]
    n = len(inputs)
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    parts, labels = [], []
    for i in range(n):
        parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
        if has_audio:
            parts.append(f"[{i}:a]aresample=48000,asetpts=PTS-STARTPTS[a{i}]")
            labels.append(f"[a{i}]")
    parts.append("".join(labels) + f"concat=n={n}:v=1:a={int(has_audio)}" + ("[vc][ac]" if has_audio else "[vc]"))
    parts.append(f"[vc]{picture},ass={ass_name}[vout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]"]
    cmd += ["-map", "[ac]" if has_audio else f"{n}:a"]
    duration = sum(b - a for _, _, a, b in inputs)
    cmd += ["-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "pcm_s16le", "-ar", "48000", str(master)]
    return cmd


def check_quality(source, segments):
    """Before any HD is downloaded: refuse the Segmenti on stretches whose HD picture is blocks (Twitch lives,
    ADR 0004), measured chunk by chunk and second by second, with a small guard around each Segmento.
    Seconds that cannot be measured are not cut either: better no clip than a blocky one."""
    problems, unknown = [], []
    for a, b in segments:
        try:
            spans = source.blocky_spans(a - quality.GUARD, b + quality.GUARD, precise=True)
        except SourceError as e:
            raise SourceError(f"{e}. Senza questa misura il render di una live Twitch si ferma: potrebbe essere a "
                              "quadretti.")
        if spans is None:
            return
        blocky, missing = quality.blocks(spans), quality.unmeasured(spans)
        if blocky:
            problems.append(f"segmento [{a}, {b}]: {quality.spans_text(blocky)}")
        if missing:
            unknown.append(f"segmento [{a}, {b}]: {quality.spans_text(missing)}")
    if problems:
        raise RecipeError(f"la live è a quadretti (sotto {quality.mbps_text(quality.LOW_MBPS)}) in "
                          f"{'; '.join(problems)}. Nessun filtro la salva: togli quei secondi dai segmenti; se ci "
                          "cade il payoff, scarta il momento.")
    if unknown:
        raise SourceError(f"{NOT_MEASURED} in {'; '.join(unknown)}: Twitch non ha risposto per quei pezzi. "
                          "Riprova tra poco: senza la misura quei secondi non si montano.")


def clip_inputs(source, segments):
    """For each Segmento, the best-quality file that holds it and that file's offset, checked to really reach
    the Segmento's end (an HD stream can end a little before the light copy)."""
    source.prepare(segments)
    inputs = []
    for a, b in segments:
        part, offset = source.clip_input(a, b)
        reach = streams(part).video
        if reach is None or offset + reach < b - END_SLACK:
            raise RecipeError(f"segmento [{a}, {b}] oltre la fine del video in HD "
                              f"({offset + (reach or 0):.2f} s): accorcialo o spostalo.")
        inputs.append((part, offset, a, b))
    return inputs


def _confident_language(transcript):
    """The language of a cached whole Trascrizione when it can be trusted: forced, or detected surely."""
    if not transcript:
        return None
    forced = (transcript.get("key") or {}).get("forced_language")
    sure = (transcript.get("language_probability") or 0) >= UNSURE_LANGUAGE
    return forced or (transcript.get("language") if sure else None)


def _transcript(source, s, recipe, inputs):
    """Short Sorgenti: the whole shared Trascrizione. Long ones (lives): only the Segmenti, heard from the files
    the Clip is cut from (for a link: the HD sections, so no light copy is downloaded), with the better model,
    in the language of the Shortlist's Trascrizione when that one is forced or sure."""
    if s.audio <= LONG_SOURCE:
        return transcript_for(source.path, recipe.language)
    work = Path("work") / recipe.id / "segments_transcript.json"
    timeline = source.local_timeline()
    known = recipe.language or _confident_language(cached_transcript(timeline) if timeline else None)
    key = {"source": source.ref, "files": [[str(p), p.stat().st_size, p.stat().st_mtime_ns] for p, *_ in inputs],
           "segments": recipe.segments, "language": known, "model": explicit_model() or SHORT_MODEL}
    try:
        data = json.loads(work.read_text(encoding="utf-8"))
        if data.get("key") == key:
            return data
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        pass
    data = {**transcribe_parts(inputs, language=known), "key": key}
    work.parent.mkdir(parents=True, exist_ok=True)
    work.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _picture(recipe, inputs, cuts, cmd_file, notices):
    """The filter that makes the vertical frame, and the caption height that goes with it. When the crop
    follows a face its moves go to `cmd_file` (ffmpeg sendcmd), one line per change, timed half a frame
    early so each lands on its own frame of the 30 fps timeline; `cuts` are the Segmento starts (Clip time)."""
    if recipe.reframe == "center":
        return CENTRE_CROP, CAPTION_Y
    src_w, src_h = frame_size(inputs[0][0])
    samples = reframe.detect_faces(inputs)
    duration = sum(b - a for _, _, a, b in inputs)
    if recipe.reframe == "stack":
        panels = reframe.plan_stack(samples, src_w, src_h)
        if panels:
            (x0, y0, w0, h0), (x1, y1, w1, h1) = panels
            half = H // 2
            return (f"fps={FPS},split=2[top][bottom];[top]crop={w0}:{h0}:{x0}:{y0},scale={W}:{half}[p0];"
                    f"[bottom]crop={w1}:{h1}:{x1}:{y1},scale={W}:{half}[p1];[p0][p1]vstack,setsar=1"), half
        notices.append("reframe stack: si vede una sola persona, il ritaglio segue il suo volto")
    plan = reframe.plan_speaker(samples, src_w, src_h, duration, cuts)
    if not plan.found:
        notices.append("reframe: nessun volto trovato, ritaglio al centro")
    notices.extend(plan.notes)
    lines, last = [], None
    for frame, (x, y) in enumerate(plan.positions):
        if (x, y) != last:
            lines.append(f"{max(0.0, (frame - 0.5) / FPS):.4f} crop@rf x {x}, crop@rf y {y};")
            last = (x, y)
    cmd_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    x0, y0 = plan.positions[0]
    # ffmpeg runs in out/<id>/: the moves stay in work/<id>/ (the id allows only [A-Za-z0-9_-])
    return (f"fps={FPS},sendcmd=f=../../{cmd_file.as_posix()},crop@rf=w={plan.crop_w}:h={plan.crop_h}:x={x0}:y={y0},"
            f"scale={W}:{H},setsar=1"), CAPTION_Y


def render(recipe, margin=DEFAULT_MARGIN):
    """Render `recipe` to out/<id>/<id>.mp4 plus out/<id>/<id>.ass (hook and captions).
    Working files stay in work/<id>/. Returns the Clip path and the notices for Bogdan."""
    source = open_source(recipe.source, recipe.base_dir, margin=margin)
    s = source.streams()
    if s.video is None:
        raise RenderError(f"il sorgente {recipe.source} non ha video")
    check_segments(recipe.segments, s)
    notices = [f"campo della ricetta non usato (ancora): \"{k}\"" for k in recipe.ignored]
    check_quality(source, recipe.segments)
    inputs = clip_inputs(source, recipe.segments)
    if recipe.transcript:
        transcript = load_transcript(recipe.transcript)
    elif s.audio is not None:
        transcript = _transcript(source, s, recipe, inputs)
        note = language_notice(transcript, recipe.language)
        if note:
            notices.append(note)
    else:
        transcript = {"language": None, "words": []}
        notices.append("il sorgente è senza audio: la clip è muta e senza sottotitoli")

    out_dir, work_dir = Path("out") / recipe.id, Path("work") / recipe.id
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    cuts, t = [], 0.0
    for a, b in recipe.segments[:-1]:
        t += b - a
        cuts.append(round(t, 3))
    ass_name = f"{recipe.id}.ass"        # the id allows only [A-Za-z0-9_-]: safe inside a filtergraph
    cmd_file = work_dir / "reframe.cmd"
    master = (work_dir / "master.mov").resolve()
    picture, caption_y = _picture(recipe, inputs, cuts, cmd_file, notices)
    write_ass(out_dir / ass_name, clip_words(transcript["words"], recipe.segments), recipe.hook,
              recipe.duration, cuts, caption_y)
    _run(_master_command(inputs, s.audio is not None, ass_name, master, picture), "montare la clip", cwd=out_dir)
    clip = (out_dir / f"{recipe.id}.mp4").resolve()
    try:
        if level(master, clip) is None and s.audio is not None:
            notices.append("l'audio del sorgente è muto: la clip esce senza suono")
    finally:
        master.unlink(missing_ok=True)
    return Rendered(clip=clip, notices=notices)
