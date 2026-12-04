"""From a Ricetta to a Clip: cut the Segmenti (sped up where asked), build the picture (talk reframing or game +
webcam layouts) with hook, captions, Note, final question and effects, mix the sound with our own effects, level
it to -14 LUFS. Adapted from wastedclips-studio (studio.py: render, level_fix)."""
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from content_engine import audio, overlays, quality, reframe, sfx
from content_engine.captions import (ad_event, caption_events, clean_words, cue_event, kinetic_events, note_event,
                                     write_ass)
from content_engine.cover import covers, default_y, make_covers
from content_engine.errors import RecipeError, RenderError, SourceError
from content_engine.fields import italian_number
from content_engine.geometry import CLIP_H as H, CLIP_W as W, FPS
from content_engine.layouts import (FLASH_SECS, Graph, covered_rows, decorate, find_webcam, fonts_dir, game_picture,
                                    places, talk_picture)
from content_engine.overlays import parse_words
from content_engine.recipe import PANEL_LAYOUTS
from content_engine.media import MAX_TRUE_PEAK, TARGET_LUFS, frame_size, loudness, streams
from content_engine.sources import DEFAULT_MARGIN, NOT_MEASURED, open_source
from content_engine.transcript import (LONG_SOURCE, SHORT_MODEL, UNSURE_LANGUAGE, cached_transcript, explicit_model,
                                      language_notice, load_transcript, transcribe_parts, transcript_for)

LUFS_TOLERANCE = 0.7      # the render aims inside this; the Cancello accepts a little more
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
    lufs, _ = loudness(master)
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
            lufs, peak = loudness(tmp)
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


CENTRE_CROP = f"crop=w='min(iw,ih*9/16)':h='min(ih,iw*16/9)',scale={W}:{H},setsar=1"
PRESET = os.environ.get("CONTENT_ENGINE_X264_PRESET", "medium")
CRF = 17


def _master_command(inputs, timeline, graph, mix, master, cover_frame=None):
    """One input per Segmento, seeked by ffmpeg: decoding only what each cut needs keeps memory flat even
    when the preview comes from far ahead in the Sorgente. `inputs` are `(file, offset, a, b)`: the Segmento
    a..b (Sorgente time) inside the best-quality file for it (the file itself, or an HD section of a link),
    which starts at Sorgente time `offset`. Then the stills of `graph` (looped) and the mixed sound."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for part, offset, a, b in inputs:
        cmd += ["-ss", f"{a - offset:.3f}", "-to", f"{b - offset:.3f}", "-i", str(part)]
    for still in graph.images:
        cmd += ["-loop", "1", "-framerate", str(graph.fps), "-t", f"{timeline.duration:.3f}", "-i", str(still)]
    cmd += ["-i", str(mix)]
    n = len(inputs)
    joins = [f"[{i}:v]setpts=(PTS-STARTPTS)/{p.speed:.4f}[v{i}]" for i, p in enumerate(timeline.pieces)]
    joins.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,fps={graph.fps}[joined]")
    cmd += ["-filter_complex", ";".join(joins + graph.chains), "-map", "[vout]", "-map", f"{n + len(graph.images)}:a",
            "-t", f"{timeline.duration:.3f}", "-c:v", "libx264", "-preset", PRESET, "-crf", str(CRF),
            "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le", "-ar", "48000", str(master)]
    if cover_frame is not None:                     # the clean picture at the cover's second (content_engine.cover)
        cmd += ["-map", "[cover]", "-frames:v", "1", "-update", "1", str(cover_frame)]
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


def _talk_frame(recipe, inputs, timeline, cmd_file, notices):
    """The filter that makes the vertical frame of the talk layouts. When the crop follows a face its moves go to
    `cmd_file` (ffmpeg sendcmd), one line per change, timed half a frame early so each lands on its own frame
    of the 30 fps timeline."""
    if recipe.layout == "center":
        return CENTRE_CROP
    src_w, src_h = frame_size(inputs[0][0])
    samples = [(round(timeline.from_unsped(t), 3), faces) for t, faces in reframe.detect_faces(inputs)]
    duration = timeline.duration
    if recipe.layout == "stack":
        panels = reframe.plan_stack(samples, src_w, src_h)
        if panels:
            (x0, y0, w0, h0), (x1, y1, w1, h1) = panels
            half = H // 2
            return (f"split=2[top][bottom];[top]crop={w0}:{h0}:{x0}:{y0},scale={W}:{half}[p0];"
                    f"[bottom]crop={w1}:{h1}:{x1}:{y1},scale={W}:{half}[p1];[p0][p1]vstack,setsar=1")
        notices.append("reframe stack: si vede una sola persona, il ritaglio segue il suo volto")
    plan = reframe.plan_speaker(samples, src_w, src_h, duration, timeline.cuts)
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
    return (f"sendcmd=f=../../{cmd_file.as_posix()},crop@rf=w={plan.crop_w}:h={plan.crop_h}:x={x0}:y={y0},"
            f"scale={W}:{H},setsar=1")


def _source_fps(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        num, _, den = r.stdout.strip().partition("/")
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 30.0


def beats_on_clip(timeline, beats, punch):
    """The Ricetta's beats (Sorgente seconds) on the Clip: punch-in stretches (split at cuts), punch sound cues
    (one where each beat starts, not again after a cut), payoff instants, and the beats the Clip never shows."""
    zooms, cues, payoffs, missed = [], [], [], []
    for a, b in beats["punch"]:
        ranges = timeline.span_to_clip(a, b)
        if not ranges:
            missed.append(a)
            continue
        starts = timeline.to_clip(a)
        zooms += ranges
        cues += [r for r in ranges if any(abs(r[0] - t) < 1e-6 for t in starts)] or ranges[:1]
    for p in beats["payoff"]:
        at = timeline.to_clip(p)
        payoffs += at
        if not at:
            missed.append(p)
    if not punch:
        zooms, cues = [], []
    return sorted(zooms), sorted(cues), sorted(payoffs), sorted(missed)


def _advice(recipe, words, timeline, payoffs, missed):
    """Choices that break the editing rules without breaking the Clip: said, not refused."""
    out = []
    hook = [(w, a) for w, a in parse_words(recipe.hook, False) if any(c.isalnum() for c in w)]
    if len(hook) > 8:
        out.append(f"hook di {len(hook)} parole: le regole dicono al massimo 8 parole")
    if sum(a for _, a in hook) > 1:
        out.append("hook con più di una parola d'accento: ne va una sola tra *asterischi*")
    for p in timeline.pieces:
        if p.speed != 1.0 and any(p.at <= w[0] < p.at + p.length for w in words):
            out.append(f"segmento accelerato [{p.start}, {p.end}, {p.speed:g}] con parlato dentro: la voce accelerata "
                       "suona falsa, accelera solo i tratti senza frasi importanti")
    for t in payoffs:
        word = next((w for w in words if w[0] <= t < w[1]), None)
        if word:
            out.append(f"payoff a {t:.2f} s della clip sopra la parola \"{word[2]}\": il payoff va su un momento "
                       "visivo, mai sopra una frase importante")
    for t in missed:
        out.append(f"beat a {t} s del sorgente fuori dai segmenti: nessun effetto")
    if recipe.ad and recipe.rights != "campagna":
        out.append(f"\"ad\" con diritti \"{recipe.rights}\": la riga AD va solo nelle clip delle campagne a pagamento")
    return out


def _subtitles(recipe, words, timeline, place, ends, notices):
    """The ASS events: captions (none under a time-skip card or the final question), the kinetic hook, Note,
    final question, CTA and the paid-partnership line."""
    duration, (hide_at, ask_at, cta_at) = timeline.duration, ends
    words = [w for w in words if not any(c["at"] - 0.05 <= w[0] < c["at"] + c["dur"] for c in recipe.cards)]
    events = caption_events(recipe.captions, words, place.cap_y, hide_at, timeline.cuts, recipe.brand)
    if recipe.hook and recipe.hook_style == "kinetic":
        events += kinetic_events(recipe.hook, hide_at, recipe.brand)
    for note in recipe.notes:
        if note["from"] >= duration:
            notices.append(f"nota oltre la fine della clip ({duration:.1f} s), non montata: {note['text'][:40]!r}")
            continue
        events.append(note_event({**note, "to": min(note["to"], duration)}, int(note.get("y", place.note_y))))
    if recipe.ask:
        events.append(cue_event(recipe.ask["text"], ask_at, ask_at + recipe.ask["secs"], place.cue_y))
    if recipe.cta:
        events.append(cue_event(recipe.cta, cta_at, duration, place.cue_y))
    if recipe.ad:
        events.append(ad_event(place.ad_y, min(3.0, duration)))
    return events


def _cover_branch(g, recipe, work_dir):
    """When the Ricetta asks for a cover: split the framed picture before the texts, and send the frame at the
    cover's second to [cover]. Returns where that frame goes, or None."""
    if not recipe.cover:
        return None
    clean, frame = g.label("cv"), g.label("cv")
    g.add(f"[{g.current}]split[{clean}][{frame}];"
          f"[{frame}]trim=start={recipe.cover['at']:.3f},setpts=PTS-STARTPTS,format=rgb24[cover]")
    g.current = clean
    path = work_dir / "cover.png"
    path.unlink(missing_ok=True)                    # never the frame of an earlier render
    return path


def render(recipe, margin=DEFAULT_MARGIN):
    """Render `recipe` to out/<id>/<id>.mp4 plus out/<id>/<id>.ass (captions and the other subtitles).
    Working files stay in work/<id>/. Returns the Clip path and the notices for Bogdan."""
    source = open_source(recipe.source, recipe.base_dir, margin=margin)
    s = source.streams()
    if s.video is None:
        raise RenderError(f"il sorgente {recipe.source} non ha video")
    timeline = recipe.timeline
    check_segments(timeline.segments, s)
    notices = [f"campo della ricetta non usato (ancora): \"{k}\"" for k in recipe.ignored]
    check_quality(source, timeline.segments)
    inputs = clip_inputs(source, timeline.segments)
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
    words = timeline.words(clean_words(transcript["words"], recipe.fixes))

    out_dir, work_dir = Path("out") / recipe.id, (Path("work") / recipe.id)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    work_dir = work_dir.resolve()
    game = recipe.layout in PANEL_LAYOUTS          # a game or a screen in a panel, maybe a webcam
    fps = recipe.fps or (60 if game and _source_fps(inputs[0][0]) >= 50 else 30)
    if not game and fps != FPS:
        notices.append("fps 60 vale solo per i layout di gioco e dello schermo: la clip esce a 30")
        fps = FPS
    place = places(recipe)
    duration = timeline.duration
    punches, cues, payoffs, missed = beats_on_clip(timeline, recipe.beats, "punch" in recipe.fx)
    notices += _advice(recipe, words, timeline, payoffs, missed)
    cta_at = duration - recipe.cta_secs if recipe.cta else None
    hide_at = cta_at if cta_at is not None else duration
    ask_at = hide_at - recipe.ask["secs"] if recipe.ask else None
    if ask_at is not None:
        hide_at = ask_at
    if hide_at <= 0:
        raise RecipeError(f"la clip dura {duration:.1f} s: troppo poco per la domanda finale e la CTA")

    g = Graph(first_input=len(inputs), fps=fps, duration=duration, work=work_dir)
    if game:
        src_w, src_h = frame_size(inputs[0][0])
        face = recipe.face or (find_webcam(inputs, src_w, src_h, notices) if recipe.needs_webcam else None)
        game_picture(g, recipe, src_w, src_h, face, punches, payoffs)
    else:
        frame = _talk_frame(recipe, inputs, timeline, Path("work") / recipe.id / "reframe.cmd", notices)
        talk_picture(g, recipe, frame, punches, payoffs)
    cover_frame = _cover_branch(g, recipe, work_dir)
    ass_name = f"{recipe.id}.ass"        # the id allows only [A-Za-z0-9_-]: safe inside a filtergraph
    write_ass(out_dir / ass_name, _subtitles(recipe, words, timeline, place, (hide_at, ask_at, cta_at), notices),
              recipe.brand)
    if not fonts_dir() and overlays.shipped(recipe.brand.font):
        notices.append(f"font {recipe.brand.font}: il percorso del motore ({overlays.FONTS}) ha caratteri che ffmpeg "
                       "non accetta, quindi i sottotitoli escono in un altro font. Sposta il motore in una cartella "
                       "senza ' : , ; [ ]")
    decorate(g, recipe, place, hide_at, payoffs, ass_name)

    has_audio = s.audio is not None
    sounds = (sfx.pack_events(recipe.sfx, cues, payoffs, ask_at if ask_at is not None else cta_at)
              + sfx.card_sounds(recipe.cards)) if has_audio else []
    mix, master = work_dir / "mix.wav", work_dir / "master.mov"
    clip = (out_dir / f"{recipe.id}.mp4").resolve()
    try:
        audio.mix(inputs, timeline, mix, sounds, recipe.cards, recipe.voice_focus, recipe.game_bed,
                  has_audio=has_audio, voice=recipe.voice)
        _run(_master_command(inputs, timeline, g, mix, master, cover_frame), "montare la clip", cwd=out_dir)
        if level(master, clip) is None and has_audio:
            notices.append("l'audio del sorgente è muto: la clip esce senza suono")
    finally:
        master.unlink(missing_ok=True)
        mix.unlink(missing_ok=True)
    made = covers(out_dir, recipe.id)
    if cover_frame is not None:
        if not cover_frame.is_file():
            raise RenderError(f"non ho il fotogramma della copertina al secondo {italian_number(recipe.cover['at'])}"
                              " della clip: prova un secondo un po' prima")
        y = recipe.cover["y"] if recipe.cover["y"] is not None else default_y(recipe)
        make_covers(cover_frame, recipe.cover["title"], *made, brand=recipe.brand, upper=recipe.upper, y=y,
                    work=work_dir)
        cover_frame.unlink(missing_ok=True)
    else:
        for old in made:                            # a cover the Ricetta no longer asks for
            old.unlink(missing_ok=True)
    # for the Cancello: where the game panel is, when the payoffs land and the flash brightens the picture,
    # where the texts are
    flashes = [[round(p, 3), round(p + FLASH_SECS, 3)] for p in payoffs] if "flash" in recipe.fx else []
    info = {"layout": recipe.layout, "panel": list(place.panel), "payoffs": [round(p, 3) for p in payoffs],
            "flashes": flashes, "texts": [list(rows) for rows in covered_rows(recipe, place)]}
    profile = recipe.profile
    if profile is not None and (profile.min_secs is not None or profile.max_secs is not None):
        info["durations"] = [profile.min_secs, profile.max_secs]          # the Profilo's limits, for the Cancello
    (work_dir / "clip.json").write_text(json.dumps(info), encoding="utf-8")
    return Rendered(clip=clip, notices=notices)
