"""The Cancello: automatic checks on a finished Clip and the Foglio di revisione for the visual check.

The picture is read at 10 frames a second, scaled to 135x240 and in grey. In game layouts only the game panel
counts (the render writes where it is in work/<id>/clip.json) and every number is the median over 15x15 cells,
so subtitles, notes and the hook drawn over the panel do not hide a frozen game. Talk layouts use the whole
frame (the picture of a person talking is mostly still; what moves is small)."""
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from content_engine import overlays
from content_engine.errors import EngineError, RenderError
from content_engine.geometry import CLIP_H, CLIP_W
from content_engine.media import frame_size, streams
from content_engine.recipe import GAME_LAYOUTS

RATE = 10                       # frames a second read for the checks
SMALL_W, SMALL_H = CLIP_W // 8, CLIP_H // 8
CELL = 15                       # cell side, in small pixels (120 px of the Clip)
MAX_STILL = 2.0                 # seconds of dark or frozen picture allowed
MAX_SAME = 3.0                  # seconds without a real change of picture allowed
FROZEN = 0.3                    # mean grey difference between consecutive frames under which nothing moves
CHANGED = 3.0                   # difference across one second over which the picture has changed
DARK = 20                       # mean grey level under which the picture is dark
LUFS, LUFS_TOLERANCE, MAX_PEAK = -14.0, 1.0, -1.0
SILENCE_DB, MAX_SILENCE = -50, 2.0
CAPTION_STYLES = ("Pop", "Kara", "Clean", "Boxed")
FPS_OK = (30, 60)
MIN_SECS, MAX_SECS = 7.0, 60.0
TILES, TILE_W, TILE_H = 10, CLIP_W // 5, CLIP_H // 5
LOOK = "a vista: volto nel quadro · hook leggibile · logo che non copre l'azione · payoff visibile"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    spans: list = field(default_factory=list)       # (start, end) in Clip seconds where it failed


@dataclass
class GateResult:
    clip: Path
    checks: list
    sheet: Path
    report: Path

    @property
    def ok(self):
        return all(c.ok for c in self.checks)

    @property
    def reasons(self):
        return [f"{c.name}: {c.detail}" for c in self.checks if not c.ok]


def _it(n, digits=1):
    return f"{n:.{digits}f}".replace(".", ",")


def _span_text(a, b):
    return f"da {_it(a)} a {_it(b)} s"


def clip_info(clip):
    """What the render wrote about the Clip (layout, game panel, payoffs), when the Clip sits in out/<id>/."""
    if clip.parent.name != clip.stem or clip.parent.parent.name != "out":
        return {}
    path = clip.parents[2] / "work" / clip.stem / "clip.json"
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return info if isinstance(info, dict) else {}


def _panel(info):
    """The game panel (x0, y0, x1, y1) in Clip pixels, and whether it is one (cells and medians) or the frame."""
    box = info.get("panel")
    if info.get("layout") in GAME_LAYOUTS and isinstance(box, list) and len(box) == 4 and \
            all(isinstance(v, (int, float)) for v in box):
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(CLIP_W, x1), min(CLIP_H, y1)
        if x1 - x0 >= 8 * CELL and y1 - y0 >= 8 * CELL:
            return (x0, y0, x1, y1), True
    return (0, 0, CLIP_W, CLIP_H), False


def read_frames(clip, box):
    """The picture of `box` at RATE frames a second, small and grey: an array (frames, height, width)."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(clip), "-an", "-vf",
                        f"fps={RATE},scale={SMALL_W}:{SMALL_H}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RenderError(f"non riesco a leggere le immagini di {clip.name}: è un video valido?")
    frames = np.frombuffer(r.stdout, np.uint8)
    frames = frames[:len(frames) // (SMALL_W * SMALL_H) * SMALL_W * SMALL_H].reshape(-1, SMALL_H, SMALL_W)
    x0, y0, x1, y1 = (v // 8 for v in box)
    return frames[:, y0:y1, x0:x1].astype(np.int16)


def _cells(a):
    """Mean of every CELL x CELL square: (frames, cells)."""
    n, h, w = a.shape
    a = a[:, :h // CELL * CELL, :w // CELL * CELL]
    return a.reshape(n, h // CELL, CELL, w // CELL, CELL).mean(axis=(2, 4)).reshape(n, -1)


def _change(a, b, cells):
    d = np.abs(a - b)
    return np.median(_cells(d), axis=1) if cells else d.mean(axis=(1, 2))


def _runs(mask):
    """(first, last + 1) of every run of True."""
    runs, start = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            runs.append((start, i))
            start = None
    return runs


def picture_checks(frames, cells):
    """apertura, buio, fermo and cambi on the frames of the panel."""
    if len(frames) < RATE + 1:
        return [Check(name, False, "la clip è troppo corta per misurare l'immagine")
                for name in ("apertura", "buio", "fermo", "cambi")]
    checks = []
    opening = _change(frames[1:RATE + 1], frames[:1], cells).max()
    checks.append(Check("apertura", True, "il primo secondo si muove") if opening > CHANGED else
                  Check("apertura", False, "il primo secondo è fermo: nel primo fotogramma deve succedere "
                                           "qualcosa che si vede", [(0.0, 1.0)]))

    luma = frames.mean(axis=(1, 2))
    dark = [(a / RATE, b / RATE) for a, b in _runs(luma < DARK) if (b - a) / RATE > MAX_STILL]
    checks.append(Check("buio", not dark, "; ".join(f"buio {_span_text(a, b)}" for a, b in dark)
                        + f" (massimo {_it(MAX_STILL)} s)" if dark else "nessun tratto buio", dark))

    still = _change(frames[1:], frames[:-1], cells) < FROZEN
    frozen = [(a / RATE, b / RATE) for a, b in _runs(still) if (b - a) / RATE > MAX_STILL]
    checks.append(Check("fermo", not frozen, "; ".join(f"immagine ferma {_span_text(a, b)}" for a, b in frozen)
                        + f" (massimo {_it(MAX_STILL)} s)" if frozen else "nessun tratto fermo", frozen))

    same = _change(frames[RATE:], frames[:-RATE], cells) < CHANGED
    unchanged = [(a / RATE, (b - 1) / RATE + 1.0) for a, b in _runs(same) if (b - 1 - a) / RATE + 1.0 > MAX_SAME]
    checks.append(Check("cambi", not unchanged,
                        "; ".join(f"l'immagine non cambia {_span_text(a, b)}" for a, b in unchanged)
                        + f" (serve un cambio almeno ogni ~{_it(MAX_SAME, 0)} s)" if unchanged
                        else f"cambia almeno ogni {_it(MAX_SAME, 0)} s", unchanged))
    return checks


def _fps(clip):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                        "-of", "csv=p=0", str(clip)], capture_output=True, text=True)
    try:
        num, _, den = r.stdout.strip().partition("/")
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def format_check(clip):
    w, h = frame_size(clip)
    fps = _fps(clip)
    problems = []
    if (w, h) != (CLIP_W, CLIP_H):
        problems.append(f"{w}×{h}: la clip deve essere {CLIP_W}×{CLIP_H} (verticale)")
    if not any(abs(fps - f) < 0.5 for f in FPS_OK):
        problems.append(f"{_it(fps)} fps: servono 30 o 60")
    return Check("formato", not problems, "; ".join(problems) or f"{w}×{h}, {round(fps)} fps")


def duration_check(secs, min_secs, max_secs):
    limits = f"(limiti {_it(min_secs, 0)}–{_it(max_secs, 0)} s)"
    if secs < min_secs:
        return Check("durata", False, f"{_it(secs)} s: troppo corta {limits}")
    if secs > max_secs:
        return Check("durata", False, f"{_it(secs)} s: troppo lunga {limits}")
    return Check("durata", True, f"{_it(secs)} s {limits}")


def captions_check(clip):
    ass = clip.with_suffix(".ass")
    try:
        text = ass.read_text(encoding="utf-8")
    except OSError:
        return Check("sottotitoli", False, f"manca {ass.name}: la clip va montata dal motore")
    pattern = re.compile(r"^Dialogue:[^,]*,[^,]*,[^,]*,(" + "|".join(CAPTION_STYLES) + r"),", re.M)
    n = len(pattern.findall(text))
    return Check("sottotitoli", n > 0, f"{n} righe" if n else f"nessun sottotitolo in {ass.name}")


def _silences(clip, secs):
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(clip), "-vn", "-af",
                          f"silencedetect=n={SILENCE_DB}dB:d={MAX_SILENCE}", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    starts = [float(v) for v in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(v) for v in re.findall(r"silence_end: (-?[\d.]+)", err)]
    ends += [secs] * (len(starts) - len(ends))
    return [(max(0.0, a), b) for a, b in zip(starts, ends)]


def audio_check(clip, has_audio, secs):
    from content_engine.render import measure
    if not has_audio:
        return Check("audio", False, "la clip non ha l'audio")
    lufs, peak = measure(clip)
    problems = []
    if lufs is None or abs(lufs - LUFS) > LUFS_TOLERANCE:
        problems.append(f"volume {_it(lufs) if lufs is not None else '?'} LUFS (serve {_it(LUFS, 0)} ± "
                        f"{_it(LUFS_TOLERANCE, 0)})")
    if peak is None or peak > MAX_PEAK:
        problems.append(f"picco {_it(peak) if peak is not None else '?'} dBTP (massimo {_it(MAX_PEAK, 0)})")
    silent = _silences(clip, secs)
    problems += [f"silenzio {_span_text(a, b)}" for a, b in silent]
    return Check("audio", not problems, "; ".join(problems) or f"{_it(lufs)} LUFS, picco {_it(peak)} dBTP",
                 silent)


def _tile_times(secs, payoffs):
    times = [min(0.2, secs / 2)] + [secs * k / (TILES - 1) for k in range(1, TILES - 1)] + [max(0.0, secs - 0.3)]
    marked = set()            # the first and the last frame stay: the opening and the ending are checked by eye
    for p in payoffs:
        if 0 <= p < secs:
            i = min((k for k in range(1, TILES - 1) if k not in marked), key=lambda k: abs(times[k] - p),
                    default=None)
            if i is not None:
                times[i] = p
                marked.add(i)
    return times, marked


def _tile(clip, t):
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(clip), "-frames:v", "1", "-an",
                        "-vf", f"scale={TILE_W}:{TILE_H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True)
    if len(r.stdout) < TILE_W * TILE_H * 3:
        return Image.new("RGB", (TILE_W, TILE_H), (40, 40, 40))
    return Image.frombytes("RGB", (TILE_W, TILE_H), r.stdout[:TILE_W * TILE_H * 3])


def review_sheet(clip, secs, checks, payoffs, panel, path):
    """The Foglio di revisione: verdict and reasons on top, then TILES frames across the Clip (the payoff frames
    marked), a time bar with the failing stretches in red, and what to check by eye."""
    ok = all(c.ok for c in checks)
    lines = [f"{c.name}: {c.detail}" for c in checks if not c.ok]
    big, small, tiny = overlays.font("Black", 46), overlays.font("Bold", 24), overlays.font("Bold", 18)
    width = TILES * TILE_W
    top = 86 + 32 * len(lines)
    bar_y = top + TILE_H + 10
    sheet = Image.new("RGB", (width, bar_y + 76), (18, 18, 22))
    d = ImageDraw.Draw(sheet)
    verdict = "OK" if ok else "SCARTATA"
    d.text((20, 16), verdict, font=big, fill=(70, 210, 110) if ok else overlays.RED)
    d.text((50 + int(big.getlength(verdict)), 30), f"{clip.name} · {_it(secs)} s", font=small, fill=(220, 220, 220))
    for k, line in enumerate(lines):
        d.text((20, 80 + 32 * k), line[:170], font=small, fill=(255, 255, 255))
    spans = [s for c in checks if not c.ok for s in c.spans]
    times, marked = _tile_times(secs, payoffs)
    x0, y0, x1, y1 = (v // 5 for v in panel)
    for k, t in enumerate(times):
        im = _tile(clip, t)
        tile = ImageDraw.Draw(im)
        if panel != (0, 0, CLIP_W, CLIP_H):
            tile.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(60, 200, 230), width=1)
        bad = any(a <= t <= b for a, b in spans)
        if bad:
            tile.rectangle((0, 0, TILE_W - 1, TILE_H - 1), outline=overlays.RED, width=6)
        label = f"{_it(t)}s" + (" PAYOFF" if k in marked else "")
        tile.rectangle((4, 4, 12 + int(tiny.getlength(label)), 28), fill=(0, 0, 0))
        tile.text((8, 6), label, font=tiny, fill=overlays.YELLOW)
        sheet.paste(im, (k * TILE_W, top))
    scale = width / max(secs, 0.01)
    d.rectangle((0, bar_y, width, bar_y + 18), fill=(70, 70, 76))
    for a, b in spans:
        d.rectangle((int(a * scale), bar_y, max(int(a * scale) + 3, int(b * scale)), bar_y + 18), fill=overlays.RED)
    for p in payoffs:
        d.rectangle((int(p * scale) - 2, bar_y - 6, int(p * scale) + 2, bar_y + 24), fill=overlays.YELLOW)
    d.text((20, bar_y + 34), LOOK, font=small, fill=(200, 200, 200))
    sheet.save(path)
    return path


def gate(clip, min_secs=MIN_SECS, max_secs=MAX_SECS):
    """Every check on `clip` (an .mp4 the render made), the Foglio di revisione (<clip>.review.png) and the
    verdict with its reasons (<clip>.gate.json)."""
    clip = Path(clip).resolve()
    if not clip.is_file():
        raise EngineError(f"non trovo la clip {clip}")
    s = streams(clip)
    if s.video is None:
        raise RenderError(f"{clip.name} non ha immagini: è un video?")
    secs = s.video
    info = clip_info(clip)
    panel, cells = _panel(info)
    frames = read_frames(clip, panel)
    checks = [format_check(clip), duration_check(secs, min_secs, max_secs), *picture_checks(frames, cells),
              captions_check(clip), audio_check(clip, s.audio is not None, secs)]
    payoffs = [float(p) for p in info.get("payoffs", []) if isinstance(p, (int, float))]
    sheet = review_sheet(clip, secs, checks, payoffs, panel, clip.with_suffix(".review.png"))
    report = clip.with_suffix(".gate.json")
    result = GateResult(clip=clip, checks=checks, sheet=sheet, report=report)
    report.write_text(json.dumps({
        "clip": str(clip), "ok": result.ok, "reasons": result.reasons, "duration": round(secs, 3),
        "layout": info.get("layout"), "panel": list(panel), "payoffs": payoffs,
        "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail, "spans": [[round(a, 2), round(b, 2)]
                                                                            for a, b in c.spans]} for c in checks],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
