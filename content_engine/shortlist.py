"""The Shortlist command: Trascrizione + volume + scene changes -> candidates -> SHORTLIST.md, shortlist.json and a
preview sheet per candidate, in work/<id>/. Claude reads them and writes the Ricette."""
import io
import json
import re
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from content_engine.errors import RenderError
from content_engine.moments import build_shortlist, mmss
from content_engine.render import streams
from content_engine.transcript import language_notice, transcript_for

PREVIEW_FRAMES = 6
CELL_W = 320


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


def preview_sheet(path, n, cand, out):
    """3x2 frames spread over the candidate, each stamped with its time in the Sorgente."""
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
    sheet.save(out)


def _markdown(meta, cands):
    lines = [f"# Shortlist · {meta['id']}", "",
             f"- Sorgente: `{meta['source']}` ({mmss(meta['duration'])})",
             f"- Diritti: {meta['rights']}",
             f"- Lingua: {meta['language']} · modello Whisper: {meta['model']}",
             f"- Candidati: {len(cands)}, dal più forte. Come scegliere e scrivere le ricette: `CLAUDE.md`.", ""]
    if meta.get("notice"):
        lines += [f"> attenzione: {meta['notice']}", ""]
    for n, c in enumerate(cands, 1):
        lines += [f"## {n:02d} · {mmss(c.start)}–{mmss(c.end)} ({c.end - c.start:.0f} s) · punteggio {c.score}", "",
                  f"- Secondi nel sorgente: **{c.start} → {c.end}**",
                  f"- Motivo: {c.reason}",
                  f"- Tratti morti: " + (", ".join(f"{k} {a}→{b} ({b - a:.1f} s)" for a, b, k in c.dead) or "nessuno"),
                  f"- Anteprima: `cand_{n:02d}.png`", "", f"> {c.text}", ""]
    return "\n".join(lines)


def make_shortlist(source, clip_id, rights, language=None, max_candidates=12, work_root=Path("work")):
    """Write work/<id>/SHORTLIST.md, shortlist.json and cand_NN.png for `source`.
    Returns (SHORTLIST.md path, language notice or None, number of candidates)."""
    s = streams(source)
    if s.audio is None:
        raise RenderError("il sorgente è senza audio: senza parlato non ci sono momenti da cercare")
    say("trascrizione...")
    transcript = transcript_for(source, language)
    say("volume e cambi di scena...")
    loud, scenes = loudness_track(source), scene_changes(source)
    cands = build_shortlist(transcript["words"], loud, duration=min(s.video, s.audio), scenes=scenes,
                            max_candidates=max_candidates)
    out = work_root / clip_id
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("cand_*.png"):
        old.unlink()
    say(f"anteprime di {len(cands)} candidati...")
    for n, c in enumerate(cands, 1):
        preview_sheet(source, n, c, out / f"cand_{n:02d}.png")
    meta = {"id": clip_id, "source": str(source), "duration": min(s.video, s.audio), "rights": rights,
            "language": transcript["language"], "model": transcript.get("model"),
            "notice": language_notice(transcript, language)}
    (out / "shortlist.json").write_text(json.dumps({**meta, "candidates": [asdict(c) for c in cands]},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    md = out / "SHORTLIST.md"
    md.write_text(_markdown(meta, cands), encoding="utf-8")
    return md, meta.get("notice"), len(cands)
