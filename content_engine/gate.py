"""The Cancello: automatic checks on a finished Clip and the Foglio di revisione for the visual check.

The picture is read at RATE frames a second, scaled down by SMALL and in grey, then split into cells of
CELL x CELL. The render writes in work/<id>/clip.json where the game panel is (only that part counts in the
game layouts) and when the payoff flash brightens the picture (those frames are skipped). Every number is a
percentile over the cells, set by how much of the picture has to move or be lit (see Picture): texts drawn
over a game panel are a small part of it, so they cannot hide a frozen game."""
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from content_engine import overlays
from content_engine.captions import STYLE_NAMES
from content_engine.errors import ClipError
from content_engine.geometry import CLIP_H, CLIP_W
from content_engine.media import MAX_TRUE_PEAK, TARGET_LUFS, frame_size, loudness, streams
from content_engine.profiles import WIDEST
from content_engine.recipe import GAME_LAYOUTS, PANEL_LAYOUTS

RATE = 10                       # frames a second read for the checks
SMALL = 8                       # Clip pixels for one pixel of those frames (135 x 240)
CELL = 15                       # cell side, in small pixels (120 Clip pixels)
MIN_CELLS = 6                   # fewer cells left free of texts than this: all of them count
GAME_SHARE = 0.5                # most of the game panel has to move or be lit
TALK_SHARE = 0.1                # any real part of a talk frame (a person talking moves little of it)
MAX_STILL = 2.0                 # seconds of dark or frozen picture allowed
MAX_SAME = 3.0                  # seconds without a real change of picture allowed
FROZEN = 0.3                    # pixel difference between frames next to each other under which nothing moves
CHANGED = 3.0                   # difference of the cells' mean grey over which the picture has changed
DARK = 20                       # grey level under which a cell is dark
LUFS_TOLERANCE = 1.0
SILENCE_DB, MAX_SILENCE = -50, 2.0
FPS_OK = (30, 60)
DURATIONS = {"game": (8.0, 18.0), "talk": (15.0, 45.0), None: WIDEST}    # CLAUDE.md, when nobody says otherwise
TILES, TILE = 10, 5             # frames on the sheet, Clip pixels for one sheet pixel
AFTER_PAYOFF = 0.15             # the sheet shows the payoff just after the flash
BY_EYE = ("volto nel quadro", "hook leggibile", "logo che non copre l'azione", "payoff visibile",
          "reazione che cambia", "sottotitoli giusti")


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
    notices: list
    frames: list = field(default_factory=list)      # the times of the sheet's frames
    sheet: Path | None = None
    report: Path | None = None

    @property
    def ok(self):
        return all(c.ok for c in self.checks)

    @property
    def reasons(self):
        return [f"{c.name}: {c.detail}" for c in self.checks if not c.ok]


@dataclass(frozen=True)
class Picture:
    """The part of the Clip the picture checks watch (x0, y0, x1, y1 in Clip pixels), the share of it that has
    to move, change or be lit for the whole to count as moving, changed or lit, and the rows covered by the
    engine's texts (y0, y1): their cells are left out, so a hook or a subtitle is never the picture."""
    box: tuple
    share: float
    texts: tuple = ()

    def stat(self, grid):
        """(frames, rows, cols) of cells -> (frames,): the value that `share` of the free cells reach."""
        n, rows, cols = grid.shape
        side, top = CELL * SMALL, self.box[1] // SMALL * SMALL
        free = [not any(a < top + (i + 1) * side and b > top + i * side for a, b in self.texts) for i in range(rows)]
        keep = np.repeat(free, cols)
        if keep.sum() < MIN_CELLS:
            keep[:] = True
        return np.percentile(grid.reshape(n, -1)[:, keep], 100 * (1 - self.share), axis=1)


def _italian(n, digits=1):
    return f"{n:.{digits}f}".replace(".", ",")


def _span_text(a, b):
    return f"da {_italian(a)} a {_italian(b)} s"


def _numbers(values):
    return [float(v) for v in values if isinstance(v, (int, float))] if isinstance(values, list) else []


def clip_info(clip):
    """What the render wrote about the Clip: layout, game panel, payoffs, flashes. Empty when it is missing."""
    if clip.parent.name != clip.stem or clip.parent.parent.name != "out":
        return {}
    try:
        info = json.loads((clip.parents[2] / "work" / clip.stem / "clip.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(info, dict):
        return {}
    flashes = info.get("flashes") if isinstance(info.get("flashes"), list) else []
    flashes = [f for f in flashes if isinstance(f, list) and len(_numbers(f)) == 2]
    texts = info.get("texts") if isinstance(info.get("texts"), list) else []
    durations = info.get("durations") if isinstance(info.get("durations"), list) else []
    durations = [d if isinstance(d, (int, float)) and d > 0 else None for d in durations[:2]] if len(durations) == 2 \
        else [None, None]
    return {"layout": info.get("layout") if isinstance(info.get("layout"), str) else None, "durations": durations,
            "panel": _numbers(info.get("panel")), "payoffs": _numbers(info.get("payoffs")),
            "flashes": [tuple(_numbers(f)) for f in flashes],
            "texts": tuple(tuple(_numbers(t)) for t in texts if isinstance(t, list) and len(_numbers(t)) == 2)}


def kind(info):
    layout = info.get("layout")
    return None if layout is None else "game" if layout in GAME_LAYOUTS else "talk"


def picture_of(info):
    """What to watch: the panel in the game and screen layouts, the whole frame in the others, without the texts."""
    box, texts = info.get("panel", []), info.get("texts", ())
    if info.get("layout") in PANEL_LAYOUTS and len(box) == 4 and all(abs(v) < 10 * CLIP_H for v in box):
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(CLIP_W, x1), min(CLIP_H, y1)
        if min(x1 - x0, y1 - y0) >= 2 * CELL * SMALL:
            return Picture((x0, y0, x1, y1), GAME_SHARE, texts)
    return Picture((0, 0, CLIP_W, CLIP_H), TALK_SHARE, texts)


def read_frames(clip, picture):
    """The picture at RATE frames a second, small and grey: an array (frames, height, width)."""
    w, h = CLIP_W // SMALL, CLIP_H // SMALL
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(clip), "-an", "-vf",
                        f"fps={RATE},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise ClipError(f"non riesco a leggere le immagini di {clip.name}: rimonta la clip con il render")
    frames = np.frombuffer(r.stdout, np.uint8)
    frames = frames[:len(frames) // (w * h) * w * h].reshape(-1, h, w)
    x0, y0, x1, y1 = (v // SMALL for v in picture.box)
    return frames[:, y0:y1, x0:x1].astype(np.int16)


def skip_flashes(frames, flashes):
    """The frames brightened by a payoff flash, replaced by the frame before (after, at the very start)."""
    frames = frames.copy()
    for a, b in flashes:
        hit = [i for i in range(len(frames)) if a - 0.5 / RATE <= i / RATE <= b + 0.5 / RATE]
        if not hit:
            continue
        keep = hit[0] - 1 if hit[0] > 0 else min(hit[-1] + 1, len(frames) - 1)
        frames[hit] = frames[keep]
    return frames


def _cells(a):
    """Mean of every CELL x CELL square: (frames, rows, cols)."""
    n, h, w = a.shape
    a = a[:, :h // CELL * CELL, :w // CELL * CELL]
    return a.reshape(n, h // CELL, CELL, w // CELL, CELL).mean(axis=(2, 4))


def motion(picture, a, b):
    """How much moves from frames `a` to `b`: pixel by pixel, so any movement counts (noise, a slow zoom)."""
    return picture.stat(_cells(np.abs(a - b)))


def change(picture, a, b):
    """How much the picture changed from `a` to `b`: the cells' mean grey, so a slow zoom on a still frame or
    noise does not count, a new scene, a camera move or a cut does."""
    return picture.stat(np.abs(_cells(a) - _cells(b)))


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


def _spans_check(name, spans, what, limit, ok_text):
    if not spans:
        return Check(name, True, ok_text)
    return Check(name, False, "; ".join(f"{what} {_span_text(a, b)}" for a, b in spans) + f" ({limit})", spans)


def picture_checks(frames, picture):
    """apertura, buio, fermo and cambi."""
    names = ("apertura", "buio", "fermo", "cambi")
    if len(frames) < RATE + 1:
        return [Check(n, False, "la clip è troppo corta per misurare l'immagine") for n in names]
    opening = change(picture, frames[1:RATE + 1], frames[:1]).max()
    checks = [Check("apertura", True, "il primo secondo cambia") if opening > CHANGED else
              Check("apertura", False, "il primo secondo è fermo: nel primo fotogramma deve succedere qualcosa "
                                       "che si vede", [(0.0, 1.0)])]
    dark = [(a / RATE, b / RATE) for a, b in _runs(picture.stat(_cells(frames)) < DARK)
            if (b - a) / RATE > MAX_STILL]
    checks.append(_spans_check("buio", dark, "buio", f"massimo {_italian(MAX_STILL)} s", "nessun tratto buio"))
    still = motion(picture, frames[1:], frames[:-1]) < FROZEN
    frozen = [(a / RATE, b / RATE) for a, b in _runs(still) if (b - a) / RATE > MAX_STILL]
    checks.append(_spans_check("fermo", frozen, "immagine ferma", f"massimo {_italian(MAX_STILL)} s",
                               "nessun tratto fermo"))
    same = change(picture, frames[RATE:], frames[:-RATE]) < CHANGED
    unchanged = [(a / RATE, (b - 1) / RATE + 1.0) for a, b in _runs(same) if (b - 1 - a) / RATE + 1.0 > MAX_SAME]
    checks.append(_spans_check("cambi", unchanged, "l'immagine non cambia",
                               f"serve un cambio almeno ogni ~{_italian(MAX_SAME, 0)} s",
                               f"cambia almeno ogni {_italian(MAX_SAME, 0)} s"))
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
        problems.append(f"{_italian(fps)} fps: servono 30 o 60")
    return Check("formato", not problems, "; ".join(problems) or f"{w}×{h}, {round(fps)} fps")


def duration_check(secs, min_secs, max_secs):
    limits = f"(limiti {_italian(min_secs, 0)}–{_italian(max_secs, 0)} s)"
    if secs < min_secs:
        return Check("durata", False, f"{_italian(secs)} s: troppo corta {limits}")
    if secs > max_secs:
        return Check("durata", False, f"{_italian(secs)} s: troppo lunga {limits}")
    return Check("durata", True, f"{_italian(secs)} s {limits}")


def captions_check(clip):
    ass = clip.with_suffix(".ass")
    try:
        text = ass.read_text(encoding="utf-8")
    except OSError:
        return Check("sottotitoli", False, f"manca {ass.name}: la clip va montata dal motore")
    styles = "|".join(STYLE_NAMES.values())
    n = len(re.findall(r"^Dialogue:[^,]*,[^,]*,[^,]*,(" + styles + r"),", text, re.M))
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
    if not has_audio:
        return Check("audio", False, "la clip non ha l'audio")
    lufs, peak = loudness(clip)
    problems = []
    if lufs is None or abs(lufs - TARGET_LUFS) > LUFS_TOLERANCE:
        problems.append(f"volume {_italian(lufs) if lufs is not None else '?'} LUFS (serve "
                        f"{_italian(TARGET_LUFS, 0)} ± {_italian(LUFS_TOLERANCE, 0)})")
    if peak is None or peak > MAX_TRUE_PEAK:
        problems.append(f"picco {_italian(peak) if peak is not None else '?'} dBTP (massimo "
                        f"{_italian(MAX_TRUE_PEAK, 0)})")
    silent = _silences(clip, secs)
    problems += [f"silenzio {_span_text(a, b)}" for a, b in silent]
    return Check("audio", not problems,
                 "; ".join(problems) or f"{_italian(lufs)} LUFS, picco {_italian(peak)} dBTP", silent)


def tile_times(secs, payoffs):
    """The times of the sheet's frames, in order, with True for a payoff frame: the first and the last frame
    always (the opening and the ending), the others spread across the Clip, the ones nearest a payoff moved just
    after it."""
    times = [min(0.2, secs / 2)] + [secs * k / (TILES - 1) for k in range(1, TILES - 1)] + [max(0.0, secs - 0.3)]
    marked = set()
    for p in sorted(payoffs):
        free = [k for k in range(1, TILES - 1) if k not in marked]
        if 0 <= p < secs and free:
            k = min(free, key=lambda k: abs(times[k] - p))
            times[k] = min(p + AFTER_PAYOFF, secs - 0.05)
            marked.add(k)
    return sorted((t, k in marked) for k, t in enumerate(times))


def _tile(clip, t):
    w, h = CLIP_W // TILE, CLIP_H // TILE
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(clip), "-frames:v", "1", "-an",
                        "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if len(r.stdout) < w * h * 3:
        return Image.new("RGB", (w, h), (40, 40, 40))
    return Image.frombytes("RGB", (w, h), r.stdout[:w * h * 3])


def review_sheet(result, secs, tiles, payoffs, picture, path):
    """The Foglio di revisione: verdict and reasons on top, then the frames across the Clip (payoff frames
    marked, the watched game panel outlined), a time bar with the failing stretches in red, what to check by eye."""
    lines = [f"attenzione: {n}" for n in result.notices] + result.reasons
    big, small, tiny = overlays.font("Black", 46), overlays.font("Bold", 24), overlays.font("Bold", 18)
    tile_w, tile_h = CLIP_W // TILE, CLIP_H // TILE
    width = TILES * tile_w
    top = 86 + 32 * len(lines)
    bar_y = top + tile_h + 10
    sheet = Image.new("RGB", (width, bar_y + 76), (18, 18, 22))
    d = ImageDraw.Draw(sheet)
    verdict = "OK" if result.ok else "SCARTATA"
    d.text((20, 16), verdict, font=big, fill=(70, 210, 110) if result.ok else overlays.RED)
    d.text((50 + int(big.getlength(verdict)), 30), f"{result.clip.name} · {_italian(secs)} s", font=small,
           fill=(220, 220, 220))
    for k, line in enumerate(lines):
        d.text((20, 80 + 32 * k), line[:170], font=small, fill=(255, 255, 255))
    spans = [s for c in result.checks if not c.ok for s in c.spans]
    x0, y0, x1, y1 = (v // TILE for v in picture.box)
    for k, (t, payoff) in enumerate(tiles):
        im = _tile(result.clip, t)
        draw = ImageDraw.Draw(im)
        if picture.box != (0, 0, CLIP_W, CLIP_H):
            draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(60, 200, 230), width=1)
        if any(a <= t <= b for a, b in spans):
            draw.rectangle((0, 0, tile_w - 1, tile_h - 1), outline=overlays.RED, width=6)
        label = f"{_italian(t)}s" + (" PAYOFF" if payoff else "")
        draw.rectangle((4, 4, 12 + int(tiny.getlength(label)), 28), fill=(0, 0, 0))
        draw.text((8, 6), label, font=tiny, fill=overlays.YELLOW)
        sheet.paste(im, (k * tile_w, top))
    scale = width / max(secs, 0.01)
    d.rectangle((0, bar_y, width, bar_y + 18), fill=(70, 70, 76))
    for a, b in spans:
        d.rectangle((int(a * scale), bar_y, max(int(a * scale) + 3, int(b * scale)), bar_y + 18), fill=overlays.RED)
    for p in payoffs:
        d.rectangle((int(p * scale) - 2, bar_y - 6, int(p * scale) + 2, bar_y + 24), fill=overlays.YELLOW)
    d.text((20, bar_y + 34), "a vista: " + " · ".join(BY_EYE), font=small, fill=(200, 200, 200))
    sheet.save(path)
    return path


def durations(info, min_secs=None, max_secs=None):
    """The durations the Clip may have. Each bound: the argument, else the Profilo's (from the render). When one of
    them sets a bound, a bound nobody sets is the widest (7 or 60 s); when none does, the layout's kind decides."""
    profile = info.get("durations", [None, None])
    low = min_secs if min_secs is not None else profile[0]
    high = max_secs if max_secs is not None else profile[1]
    default = DURATIONS[None] if low is not None or high is not None else DURATIONS[kind(info)]
    low, high = default[0] if low is None else low, default[1] if high is None else high
    if low > high:
        raise ClipError(f"durata minima {_italian(low)} s più grande della massima {_italian(high)} s: controlla "
                        "--min e --max (e le durate del profilo, se la clip ne ha uno)")
    return low, high


def gate(clip, min_secs=None, max_secs=None):
    """Every check on `clip` (out/<id>/<id>.mp4, made by the render), the Foglio di revisione (<id>.review.png)
    and the verdict with its reasons (<id>.gate.json). Durations: the arguments, else the Profilo's (from the
    render), else the rules of the layout's kind."""
    clip = Path(clip).resolve()
    if not clip.is_file():
        raise ClipError(f"non trovo la clip {clip}: dai il file montato dal render, out/<id>/<id>.mp4")
    s = streams(clip)
    if s.video is None:
        raise ClipError(f"{clip.name} non ha immagini: dai il file montato dal render, out/<id>/<id>.mp4")
    secs = s.video
    info = clip_info(clip)
    notices = [] if kind(info) else [
        f"non trovo work/{clip.stem}/clip.json: guardo tutto il quadro come per il parlato e la durata 7–60 s; "
        "in una clip di gioco i testi possono nascondere un gioco fermo. Rimonta la clip con il render"]
    min_secs, max_secs = durations(info, min_secs, max_secs)
    picture = picture_of(info)
    if kind(info) == "game" and picture.share != GAME_SHARE:
        notices.append(f"il pannello gioco in work/{clip.stem}/clip.json non si legge: guardo tutto il quadro come "
                       "per il parlato. Rimonta la clip con il render")
    frames = skip_flashes(read_frames(clip, picture), info.get("flashes", []))
    checks = [format_check(clip),
              duration_check(secs, min_secs, max_secs),
              *picture_checks(frames, picture), captions_check(clip), audio_check(clip, s.audio is not None, secs)]
    payoffs = info.get("payoffs", [])
    tiles = tile_times(secs, payoffs)
    result = GateResult(clip=clip, checks=checks, notices=notices, frames=[round(t, 2) for t, _ in tiles])
    result.sheet = review_sheet(result, secs, tiles, payoffs, picture, clip.with_suffix(".review.png"))
    result.report = clip.with_suffix(".gate.json")
    result.report.write_text(json.dumps({
        "clip": str(clip), "ok": result.ok, "reasons": result.reasons, "notices": notices, "duration": round(secs, 3),
        "layout": info.get("layout"), "panel": list(picture.box), "payoffs": payoffs, "frames": result.frames,
        "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail,
                    "spans": [[round(a, 2), round(b, 2)] for a, b in c.spans]} for c in checks],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
