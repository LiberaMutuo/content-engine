"""The picture of the Clip as an ffmpeg filtergraph: the vertical frame (talk reframing, or game + webcam
layouts), time-skip cards, the hook box or card, the logo, the payoff flash, then the subtitles.
Game + webcam layouts ported from wastedclips-studio (studio.py: crop_box, panel, render)."""
import statistics
from dataclasses import dataclass, field

from content_engine import overlays, reframe
from content_engine.errors import RecipeError
from content_engine.geometry import CLIP_H as H, CLIP_W as W

WEBCAM_GROW = 2.4         # a webcam box found from a face: this many face widths around it
PIP = {"size": 330, "x": 44, "y": 1180}


@dataclass
class Places:
    """Where things go on the 1080x1920 frame, by layout (the Studio's values), before the Ricetta's own."""
    hook_y: int
    cap_y: int
    cue_y: int            # final question and CTA
    note_y: int
    logo_y: int
    ad_y: int
    logo_w: int = 380
    logo_right: bool = False


def places(recipe):
    r = recipe
    if r.layout == "split":
        p = Places(r.seam, r.seam + 420, r.seam, 490, 176, 330)
    elif r.layout == "letter":
        p = Places(380, r.letter_y + r.letter_h - 170, r.letter_y + r.letter_h // 2, 1180, r.letter_y - 160, 170)
    elif r.layout == "full":
        p = Places(330, 1000, 760, 1180, 176, 170, logo_w=360, logo_right=True)
    else:
        p = Places(250, H // 2 if r.layout == "stack" else 1300, 960, 1180, 1460, 400)
    p.hook_y = r.hook_y if r.hook_y is not None else p.hook_y
    p.cap_y = r.cap_y if r.cap_y is not None else p.cap_y
    p.ad_y = r.ad_y if r.ad_y is not None else p.ad_y
    if r.logo:
        p.logo_w, p.logo_y = r.logo.get("w", p.logo_w), r.logo.get("y", p.logo_y)
    return p


def fit_box(x, y, w, h, aspect, src_w, src_h):
    """Shrink a box (pixels) around its centre to `aspect`, clamp it to the frame: (w, h, x, y), even sizes."""
    if w / h > aspect:
        nw = h * aspect
        x, w = x + (w - nw) / 2, nw
    else:
        nh = w / aspect
        y, h = y + (h - nh) / 2, nh
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    return w, h, int(min(max(0, x), src_w - w)), int(min(max(0, y), src_h - h))


def crop_box(src_w, src_h, aspect, zoom, cx):
    gh = src_h / max(1.0, zoom)
    gw = min(src_w, gh * aspect)
    gh = gw / aspect
    return fit_box(cx * src_w - gw / 2, (src_h - gh) / 2, gw, gh, aspect, src_w, src_h)


def between(ranges):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges) or "0"


def panel(src, out, box, ow, oh, zoom=None, shake=None, enhance=False, extra=None):
    """Crop `box` (w, h, x, y) of the source, scale it to ow x oh, optionally zoom (expression in t), shake,
    clean or sharpen."""
    cw, ch, cx, cy = box
    pre = {"hq": ",hqdn3d=1.5:1.5:6:6", "clean": ",deblock=filter=weak:block=8,hqdn3d=2:2:5:5",
           "clean_face": ",deblock=filter=strong:block=8,hqdn3d=4:3:8:8"}.get(enhance, "")
    s = f"[{src}]crop={cw}:{ch}:{cx}:{cy}{pre},scale={ow}:{oh}:flags=lanczos"
    if zoom or shake:
        z = zoom or "1"
        if shake:
            z = f"{z}+0.07*({shake})"
        s += f",scale=w='trunc({ow}*({z})/2)*2':h='trunc({oh}*({z})/2)*2':eval=frame"
        if shake:
            s += f",crop={ow}:{oh}:x='(iw-ow)/2+18*sin(t*83)*({shake})':y='(ih-oh)/2+14*cos(t*71)*({shake})'"
        else:
            s += f",crop={ow}:{oh}"
    if enhance in ("clean", "clean_face"):
        s += ",cas=0.3,eq=contrast=1.04:saturation=1.08"
    elif enhance == "hq":
        s += ",cas=0.75,eq=contrast=1.05:saturation=1.08"
    elif enhance:
        s += ",unsharp=5:5:0.8:5:5:0,eq=contrast=1.04:saturation=1.08"
    if extra:
        s += "," + extra
    return s + f",setsar=1[{out}]"


@dataclass
class Graph:
    """A filtergraph under construction: chains, extra picture inputs (looped stills), the current label."""
    first_input: int
    fps: int
    duration: float
    work: object
    chains: list = field(default_factory=list)
    images: list = field(default_factory=list)
    current: str = "base"
    _n: int = 0

    def image(self, path):
        self.images.append(path)
        return f"{self.first_input + len(self.images) - 1}:v"

    def label(self, stem):
        self._n += 1
        return f"{stem}{self._n}"

    def add(self, chain):
        self.chains.append(chain)


def find_webcam(inputs, src_w, src_h, notices):
    """The webcam box [x, y, w, h] (fractions) around the face YuNet sees most, for game layouts without
    `face`. No face: the Ricetta must say where the webcam is."""
    faces = [max(fs, key=lambda f: f.w * f.h) for _, fs in reframe.detect_faces(inputs) if fs]
    if not faces:
        raise RecipeError("questo layout ha la webcam, ma nel video non trovo nessun volto: scrivi nella ricetta "
                          "\"face\": [x, y, larghezza, altezza] della webcam, in frazioni del fotogramma")
    cx, cy = statistics.median(f.cx for f in faces), statistics.median(f.cy for f in faces)
    side = statistics.median(max(f.w, f.h) for f in faces) * WEBCAM_GROW
    x, y = max(0.0, cx - side / 2), max(0.0, cy - side / 2)
    w, h = min(side, src_w - x), min(side, src_h - y)
    box = [round(x / src_w, 3), round(y / src_h, 3), round(w / src_w, 3), round(h / src_h, 3)]
    notices.append(f"layout: webcam trovata da YuNet, \"face\": {box}. Se è giusta, scrivila nella ricetta")
    return box


def game_picture(g, recipe, src_w, src_h, face, punches, payoffs):
    """split, letter or full: the game panel and the webcam, at 1080x1920. `face` is the webcam box
    (fractions); `punches` and `payoffs` are in Clip seconds."""
    r, fx = recipe, set(recipe.fx)
    pun = between(punches) if punches else None
    shake = between([(p, p + 0.4) for p in payoffs]) if "shake" in fx and payoffs else None
    drift = 0.06 if "drift" in fx else 0.0
    zoom_game = f"1+{drift}*t/{max(g.duration, 1):.2f}+0.12*({pun or 0})" if pun or drift else None
    clean = r.enhance == "clean"

    def face_box(aspect):
        return fit_box(face[0] * src_w, face[1] * src_h, face[2] * src_w, face[3] * src_h, aspect, src_w, src_h)

    def pip(base, out, size, x, y, border=8, radius=40):
        mask = g.image(overlays.rounded_mask(g.work / f"mask_{size}.png", size, size, radius))
        plate = g.image(overlays.rounded_plate(g.work / f"plate_{size}.png", size + 2 * border, size + 2 * border,
                                               radius + border))
        pre, post = ("deblock=filter=strong:block=8,hqdn3d=4:3:8:8,", "cas=0.25") if clean else \
            ("", "unsharp=5:5:0.6:5:5:0")
        w, h, fx0, fy0 = face_box(1.0)
        g.add(f"[fs]crop={w}:{h}:{fx0}:{fy0},{pre}scale={size}:{size}:flags=lanczos,{post},format=rgba[fc];"
              f"[{mask}]format=gray[fm];[fc][fm]alphamerge[fa]")
        g.add(f"[{base}][{plate}]overlay={x - border}:{y - border}[pp];[pp][fa]overlay={x}:{y}[{out}]")

    if r.layout == "split":
        game_h, face_h = r.seam, H - r.seam
        g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs", "gp", crop_box(src_w, src_h, W / game_h, r.zoom, r.game_cx), W, game_h, zoom_game, shake,
                    enhance="clean" if clean else False, extra=r.game_eq))
        g.add(panel("fs", "fp", face_box(W / face_h), W, face_h, f"1+0.16*({pun})" if pun else None, None,
                    enhance="clean_face" if clean else "hq"))
        g.add(f"[gp][fp]vstack,drawbox=x=0:y={r.seam - 3}:w={W}:h=6:color=black:t=fill[base]")
    elif r.layout == "letter":
        top, gh = r.letter_y, r.letter_h
        if r.pip:
            g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs" if r.pip else "joined", "gp", crop_box(src_w, src_h, W / gh, r.zoom, r.game_cx), W, gh,
                    zoom_game, shake, enhance="clean" if clean else True, extra=r.game_eq))
        last = "lt" if r.pip else "base"
        g.add(f"color=c=0x0a0a0c:s={W}x{H}:r={g.fps}:d={g.duration:.3f}[page];[page][gp]overlay=0:{top}[{last}]")
        if r.pip:
            p = {"size": 330, "x": 36, "y": top + 24, **r.pip}
            pip("lt", "base", p["size"], p["x"], p["y"])
    else:
        g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs", "gf", crop_box(src_w, src_h, W / H, r.zoom, r.game_cx), W, H, zoom_game, shake,
                    enhance="clean" if clean else True, extra=r.game_eq))
        p = {**PIP, **(r.pip or {})}
        pip("gf", "base", p["size"], p["x"], p["y"])
    g.current = "base"


def talk_picture(g, recipe, picture, punches, payoffs):
    """center, auto or stack: the reframed picture (from content_engine.render), with punch-ins and shakes."""
    fx = set(recipe.fx)
    g.add(f"[joined]{picture}[talk]")
    pun = between(punches) if punches else None
    shake = between([(p, p + 0.4) for p in payoffs]) if "shake" in fx and payoffs else None
    if not pun and not shake:
        g.current = "talk"
        return
    z = f"1+0.12*({pun or 0})" + (f"+0.07*({shake})" if shake else "")
    crop = (f"crop={W}:{H}:x='(iw-ow)/2+18*sin(t*83)*({shake})':y='(ih-oh)/2+14*cos(t*71)*({shake})'" if shake
            else f"crop={W}:{H}")
    g.add(f"[talk]scale=w='trunc({W}*({z})/2)*2':h='trunc({H}*({z})/2)*2':eval=frame,{crop},setsar=1[base]")
    g.current = "base"


def decorate(g, recipe, place, hide_at, payoffs, ass_name):
    """Over the picture: time-skip cards, the hook box or card, the logo, the payoff flash, the subtitles."""
    r = recipe
    for k, c in enumerate(r.cards):
        card = g.image(_still(g, f"card_{k}.png", overlays.time_card, c["text"], c.get("sub"), int(c.get("y", 1350))))
        at, dur, out = c["at"], c["dur"], g.label("tc")
        g.add(f"[{card}]format=rgba,fade=in:st={at:.3f}:d=0.08:alpha=1,fade=out:st={at + dur - 0.1:.3f}:d=0.1:alpha=1"
              f"[{out}a];[{g.current}][{out}a]overlay=0:0:enable='between(t,{at:.3f},{at + dur:.3f})'[{out}]")
        g.current = out
    if r.hook and r.hook_style in ("box", "card"):
        path = g.work / "hook.png"
        if r.hook_style == "box":
            overlays.hook_box(path, r.hook, upper=r.hook_upper)
        else:
            overlays.hook_card(path, r.hook, r.channel, upper=r.hook_upper)
        hook, out = g.image(path), g.label("hk")
        g.add(f"[{hook}]format=rgba,fade=in:st=0:d=0.14:alpha=1,"
              f"scale=w='trunc(iw*(0.86+0.14*min(1,t/0.14))/2)*2':h=-2:eval=frame[{out}a];"
              f"[{g.current}][{out}a]overlay=x='(W-w)/2':y='{place.hook_y}-h/2':enable='lt(t,{hide_at:.3f})'[{out}]")
        g.current = out
    if r.logo:
        logo, out = g.image(r.logo["file"]), g.label("lg")
        x = W - 48 - place.logo_w if place.logo_right else (W - place.logo_w) // 2
        g.add(f"[{logo}]scale={place.logo_w}:-1[{out}a];[{g.current}][{out}a]overlay={x}:{place.logo_y}[{out}]")
        g.current = out
    if "flash" in r.fx and payoffs:
        flash = "+".join(f"0.55*between(t,{p:.3f},{p + 0.05:.3f})+0.25*between(t,{p + 0.05:.3f},{p + 0.13:.3f})"
                         for p in payoffs)
        out = g.label("fl")
        g.add(f"[{g.current}]eq=brightness='{flash}':eval=frame[{out}]")
        g.current = out
    g.add(f"[{g.current}]ass={ass_name},fps={g.fps},format=yuv420p[vout]")


def _still(g, name, draw, *args):
    path = g.work / name
    draw(path, *args)
    return path
