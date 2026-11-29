"""The Shortlist command: Trascrizione + volume + scene changes -> candidates -> SHORTLIST.md, shortlist.json and a
preview sheet per candidate, in work/<id>/. Claude reads them and writes the Ricette."""
import io
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from content_engine import quality
from content_engine.errors import RecipeError, RenderError, SourceError
from content_engine.ids import is_valid_id
from content_engine.media import streams
from content_engine.moments import build_shortlist, mmss
from content_engine.transcript import cache_path, language_notice, transcript_for

PREVIEW_FRAMES = 6
CELL_W = 320
DEAD_LABELS = {
    "mute": "silenzio (da tagliare)",
    "no_speech": "senza parole (nel parlato tagliala; nel gameplay guarda l'anteprima: se c'è azione, accelera)",
}


@dataclass
class ShortlistResult:
    markdown: Path
    candidates: int
    notices: list


def overlapping(spans, start, end):
    return [s for s in spans if quality.overlaps(s.start, s.end, start, end)]


def say(text):
    print(text, file=sys.stderr, flush=True)


def loudness_track(path):
    """Momentary loudness (LUFS) every 0.1 s -> [(t, lufs)]. Audio only: the video is not decoded."""
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=none", "-f", "null", "-"],
                       capture_output=True, text=True)
    track = []
    for line in r.stderr.splitlines():
        m = re.search(r"t:\s*([\d.]+)\s+TARGET.*?M:\s*(-?[\d.]+|-inf)", line)
        if m:
            track.append((float(m.group(1)), float(m.group(2)) if m.group(2) != "-inf" else -70.0))
    return track


def scene_changes(path, threshold=0.4):
    """Times of hard scene changes, looking at keyframes only (fast even on hours of video)."""
    r = subprocess.run(["ffmpeg", "-nostats", "-skip_frame", "nokey", "-i", str(path), "-an", "-vf",
                        f"scale=160:-2,select='gt(scene,{threshold})',showinfo", "-fps_mode", "vfr", "-f", "null",
                        "-"], capture_output=True, text=True)
    return [float(m.group(1)) for m in re.finditer(r"pts_time:\s*([\d.]+)", r.stderr)]


def _font(size):
    from PIL import ImageFont
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", "Inter:bold"], capture_output=True, text=True).stdout
        return ImageFont.truetype(path, size)
    except (OSError, FileNotFoundError):
        return ImageFont.load_default()


def _frame(path, t):
    from PIL import Image
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                        "-vf", f"scale={CELL_W}:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def preview_sheet(path, n, cand, out, blocky=()):
    """3x2 frames spread over the candidate, each stamped with its time in the Sorgente. Frames inside a
    stretch whose HD picture is blocks get a red band (the light copy cannot show the blocks)."""
    from PIL import Image, ImageDraw
    span = cand.end - cand.start
    times = [cand.start + span * (k + 0.5) / PREVIEW_FRAMES for k in range(PREVIEW_FRAMES)]
    frames = [_frame(path, t) for t in times]
    cell_h = next((f.height for f in frames if f), CELL_W * 9 // 16)
    head, cols = 44, 3
    sheet = Image.new("RGB", (CELL_W * cols, head + cell_h * (PREVIEW_FRAMES // cols)), (18, 18, 18))
    draw = ImageDraw.Draw(sheet)
    draw.text((10, 10), f"{n:02d} · {mmss(cand.start)}–{mmss(cand.end)} · {span:.0f} s · punteggio {cand.score}",
              fill=(255, 255, 255), font=_font(20))
    for k, (t, f) in enumerate(zip(times, frames)):
        x, y = CELL_W * (k % cols), head + cell_h * (k // cols)
        if f:
            sheet.paste(f.resize((CELL_W, cell_h)), (x, y))
        draw.rectangle([x, y, x + 74, y + 24], fill=(0, 0, 0))
        draw.text((x + 6, y + 3), mmss(t), fill=(255, 220, 0), font=_font(16))
        if any(start <= t < end for start, end, *_ in blocky):
            draw.rectangle([x, y + cell_h - 26, x + CELL_W - 1, y + cell_h - 1], fill=(220, 20, 20))
            draw.text((x + 6, y + cell_h - 23), "A QUADRETTI", fill=(255, 255, 255), font=_font(16))
    sheet.save(out)


def _markdown(meta, cands, spans):
    lines = [f"# Shortlist · {meta['id']}", "",
             f"- Sorgente: `{meta['source']}` ({mmss(meta['duration'])})",
             f"- Diritti: {meta['rights']}",
             f"- Lingua: {meta['language']} · modello Whisper: {meta['model']}",
             f"- Trascrizione intera: `{meta['transcript']}`",
             "- Parole con i tempi di ogni candidato: `shortlist.json`, campo `words` (per tagliare i segmenti "
             "sulle parole e saltare i tratti morti).",
             f"- Candidati: {len(cands)}, dal più forte. Come scegliere e scrivere le ricette: `CLAUDE.md`."]
    if spans is not None:
        lines.append(_quality_line(spans))
    lines.append("")
    for note in meta["notices"]:
        lines += [f"> attenzione: {note}", ""]
    for n, c in enumerate(cands, 1):
        dead = ", ".join(f"{DEAD_LABELS[k]} {a}→{b} ({b - a:.1f} s)" for a, b, k in c.dead) or "nessuno"
        here = overlapping(spans or [], c.start, c.end)
        lines += [f"## {n:02d} · {mmss(c.start)}–{mmss(c.end)} ({c.end - c.start:.0f} s) · punteggio {c.score}", "",
                  f"- Secondi nel sorgente: **{c.start} → {c.end}**",
                  f"- Motivo: {c.reason}",
                  f"- Tratti morti: {dead}"]
        if quality.blocks(here):
            lines.append(f"- **A quadretti**: {quality.spans_text(quality.blocks(here))}: fuori dai segmenti; se ci "
                         "cade il payoff, scarta il momento")
        if quality.unmeasured(here):
            lines.append(f"- Qualità non misurata: {quality.spans_text(quality.unmeasured(here))}: il render la "
                         "misura di nuovo")
        lines += [f"- Anteprima: `cand_{n:02d}.png`", "", f"> {c.text}", ""]
    return "\n".join(lines)


def _quality_line(spans):
    blocky, missing = quality.blocks(spans), quality.unmeasured(spans)
    if not blocky and not missing:
        return "- Qualità HD: nessun tratto a quadretti."
    parts = []
    if blocky:
        parts.append(f"{quality.count(len(blocky), 'tratto', 'tratti')} a quadretti (sotto "
                     f"{quality.mbps_text(quality.LOW_MBPS)}), {mmss(sum(s.end - s.start for s in blocky))} in tutto: "
                     "quei secondi non vanno nei segmenti, il render li rifiuta")
    if missing:
        parts.append(f"{quality.count(len(missing), 'tratto non misurato', 'tratti non misurati')} (Twitch non ha "
                     "risposto): il render li misura di nuovo")
    return "- Qualità HD: " + "; ".join(parts) + "."


def _quality_fields(spans):
    """For shortlist.json: `blocky` [[from, to, Mbps]] and `unmeasured` [[from, to]]; both None when the
    Sorgente is not measured (files, YouTube) or the measure failed."""
    if spans is None:
        return {"blocky": None, "unmeasured": None}
    return {"blocky": [list(s) for s in quality.blocks(spans)],
            "unmeasured": [[s.start, s.end] for s in quality.unmeasured(spans)]}


def make_shortlist(source, shortlist_id, rights, language=None, max_candidates=12, work_root=Path("work")):
    """Write work/<id>/SHORTLIST.md, shortlist.json and cand_NN.png for a Sorgente (content_engine.sources).
    The Shortlist works on the whole timeline (the light copy, for a link); the Ricette point to `source.ref`."""
    if not is_valid_id(shortlist_id):
        raise RecipeError(f"--id non valido: {shortlist_id!r} (solo lettere, numeri, _ e -, senza spazi né /)")
    timeline = source.path
    s = streams(timeline)
    if s.audio is None:
        raise RenderError("il sorgente è senza audio: senza parlato non ci sono momenti da cercare")
    if s.video is None:
        raise RenderError("il sorgente non ha video: servono le immagini per le anteprime")
    duration = s.usable
    say("trascrizione...")
    transcript = transcript_for(timeline, language)
    say("volume e cambi di scena...")
    loud, scenes = loudness_track(timeline), scene_changes(timeline)
    cands = build_shortlist(transcript["words"], loud, duration=duration, scenes=scenes,
                            max_candidates=max_candidates)
    notices = [n for n in [language_notice(transcript, language)] if n]
    try:
        spans = source.blocky_spans()                       # None: this Sorgente is not measured
    except SourceError as e:
        spans = None
        notices.append(f"{str(e).rstrip('.')}. Guarda bene le anteprime: i tratti a quadretti non sono segnati "
                       "(il render li controlla comunque).")
    out = work_root / shortlist_id
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("cand_*.png"):
        old.unlink()
    say(f"anteprime di {len(cands)} candidati...")
    for n, c in enumerate(cands, 1):
        preview_sheet(timeline, n, c, out / f"cand_{n:02d}.png", quality.blocks(spans or []))
    meta = {"id": shortlist_id, "source": source.ref, "duration": duration, "rights": rights,
            "language": transcript["language"], "model": transcript.get("model"),
            "transcript": str(cache_path(timeline, transcript["key"]["forced_language"]).resolve()),
            "notices": notices, **_quality_fields(spans)}
    rows = [{**asdict(c), **_quality_fields(overlapping(spans, c.start, c.end) if spans is not None else None)}
            for c in cands]
    (out / "shortlist.json").write_text(json.dumps({**meta, "candidates": rows}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    md = out / "SHORTLIST.md"
    md.write_text(_markdown(meta, cands, spans), encoding="utf-8")
    return ShortlistResult(markdown=md, candidates=len(cands), notices=notices)
