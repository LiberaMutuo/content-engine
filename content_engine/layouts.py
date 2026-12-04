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
FLASH_SECS = 0.13         # the payoff flash: bright for 0.05 s, then fading


@dataclass
class Places:
    """Where things go on the 1080x1920 frame, by layout (the Studio's values), before the Ricetta's own."""
    hook_y: int
    cap_y: int
    cue_y: int            # final question and CTA
    note_y: int
    logo_y: int | None    # None: under the hook (facefirst)
    ad_y: int
    logo_w: int = 560
    logo_right: bool = False
    panel: tuple = (0, 0, W, H)     # where the game picture is (x0, y0, x1, y1): what the Cancello watches


SEAMS = {"split": 1010, "facefirst": 820}     # where the game panel meets the webcam, by default


def seam(recipe):
    return recipe.seam or SEAMS[recipe.layout]


def places(recipe):
    r = recipe
    if r.layout == "split":
        y = seam(r)
        p = Places(hook_y=y, cap_y=min(y + 420, 1800), cue_y=y, note_y=490, logo_y=176, ad_y=330, panel=(0, 0, W, y))
    elif r.layout == "facefirst":
        y = seam(r)
        p = Places(hook_y=y, cap_y=min(y + 570, 1800), cue_y=y, note_y=min(y + 360, 1700), logo_y=None,
                   ad_y=330, panel=(0, y, W, H))
    elif r.layout == "letter":
        p = Places(hook_y=380, cap_y=r.letter_y + r.letter_h - 170, cue_y=r.letter_y + r.letter_h // 2, note_y=1180,
                   logo_y=r.letter_y - 160, ad_y=170, panel=(0, r.letter_y, W, r.letter_y + r.letter_h))
    elif r.layout == "screen":   # the hook above the screen, the subtitles under it, off the screen's text
        bottom = r.letter_y + r.letter_h
        p = Places(hook_y=330, cap_y=min(bottom + 150, 1800), cue_y=r.letter_y + r.letter_h // 2,
                   note_y=min(bottom + 330, 1700), logo_y=r.letter_y - 140, ad_y=170,
                   panel=(0, r.letter_y, W, bottom))
    elif r.layout == "full":     # the Studio drew no box hook here: ours sits at 330, so the AD line moves up
        p = Places(hook_y=330, cap_y=1000, cue_y=760, note_y=1180, logo_y=176, ad_y=170, logo_w=360, logo_right=True)
    else:
        p = Places(hook_y=250, cap_y=H // 2 if r.layout == "stack" else 1300, cue_y=960, note_y=1180, logo_y=1460,
                   ad_y=400)
    p.hook_y = r.hook_y if r.hook_y is not None else p.hook_y
    p.cap_y = r.cap_y if r.cap_y is not None else p.cap_y
    p.ad_y = r.ad_y if r.ad_y is not None else p.ad_y
    if r.logo:
        p.logo_w, p.logo_y = r.logo.get("w", p.logo_w), r.logo.get("y", p.logo_y)
    return p


def covered_rows(recipe, place):
    """The rows of the Clip (y0, y1) where the engine draws texts over the picture: hook, subtitles, notes, final
    question or CTA, AD line, logo. Generous: the Cancello leaves them out when it looks at the picture."""
    r, p = recipe, place
    rows = [(p.cap_y - 130, p.cap_y + 130)]
    if r.hook:
        rows.append((p.hook_y - 200, p.hook_y + 200))
    if r.notes:
        rows.append((p.note_y - 100, p.note_y + 100))
    if r.ask or r.cta:
        rows.append((p.cue_y - 150, p.cue_y + 150))
    if r.ad:
        rows.append((p.ad_y - 10, p.ad_y + 70))
    if r.logo:
        top = p.logo_y if p.logo_y is not None else p.hook_y + 200
        rows.append((top, top + p.logo_w // 2))
    return [(max(0, a), min(H, b)) for a, b in rows]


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


ZOOM_EASE = 0.5          # seconds of each move of a screen zoom
SCREEN_PIP = 300         # Bogdan's face in the screen layout: an inset in the panel, in the webcam's corner
MAX_ZOOM = 4.0           # a zoom box shows at least a quarter of the screen's width


def _smooth(t0):
    """0 before t0, 1 after t0 + ZOOM_EASE, smoothstep between (an ffmpeg expression in t)."""
    u = f"clip((t-{t0:.3f})/{ZOOM_EASE},0,1)"
    return f"({u}*{u}*(3-2*{u}))"


def zoom_track(zooms, crop, src_w, src_h):
    """The screen panel's view over time, as ffmpeg expressions in t: (left, top, size), fractions of `crop`
    (w, h, x, y: the screen at the panel's shape). Each zoom box (fractions of the screen; None: the whole screen)
    grows to the panel's shape around its centre, stays inside the screen, and is reached in ZOOM_EASE seconds."""
    cw, ch, cx, cy = crop
    views = [(0.0, (0.0, 0.0, 1.0))]
    for z in zooms:
        if z["box"] is None:
            views.append((z["at"], (0.0, 0.0, 1.0)))
            continue
        x, y, w, h = z["box"]
        size = min(1.0, max(w * src_w / cw, h * src_h / ch, 1 / MAX_ZOOM))
        mx, my = (x * src_w + w * src_w / 2 - cx) / cw, (y * src_h + h * src_h / 2 - cy) / ch
        views.append((z["at"], (min(max(mx - size / 2, 0.0), 1 - size), min(max(my - size / 2, 0.0), 1 - size), size)))
    exprs = []
    for k in range(3):
        terms = [f"{views[0][1][k]:.5f}"]
        for (_, before), (at, after) in zip(views, views[1:]):
            if abs(after[k] - before[k]) > 1e-6:
                terms.append(f"{after[k] - before[k]:+.5f}*{_smooth(at)}")
        exprs.append("".join(terms))
    return tuple(exprs)


def zoom_crop(ow, oh, z, x="({sw}-{ow})/2", y="({sh}-{oh})/2"):
    """Scale by `z` (an expression in t) and crop back to ow×oh, centred unless `x`, `y` say otherwise ({sw}, {sh}:
    the scaled size; {ow}, {oh}: the crop's). crop's iw and ih stay those of the first frame even when scale changes
    the size frame by frame, so the scaled size is spelled out here, never read from iw/ih."""
    sizes = {"{sw}": f"(trunc({ow}*({z})/2)*2)", "{sh}": f"(trunc({oh}*({z})/2)*2)", "{ow}": str(ow), "{oh}": str(oh)}
    for key, value in sizes.items():
        x, y = x.replace(key, value), y.replace(key, value)
    return f"scale=w='{sizes['{sw}']}':h='{sizes['{sh}']}':eval=frame,crop={ow}:{oh}:x='{x}':y='{y}'"


def between(ranges):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges) or "0"


def panel(src, out, box, ow, oh, zoom=None, shake=None, enhance=None, extra=None):
    """Crop `box` (w, h, x, y) of the source, scale it to ow x oh, optionally zoom (expression in t), shake and
    treat the picture: `enhance` is None, "sharp" (light sharpening), "hq" (the webcam), "clean" or "clean_face"
    (low-bitrate lives: deblock and denoise first)."""
    cw, ch, cx, cy = box
    pre = {"hq": ",hqdn3d=1.5:1.5:6:6", "clean": ",deblock=filter=weak:block=8,hqdn3d=2:2:5:5",
           "clean_face": ",deblock=filter=strong:block=8,hqdn3d=4:3:8:8"}.get(enhance, "")
    s = f"[{src}]crop={cw}:{ch}:{cx}:{cy}{pre},scale={ow}:{oh}:flags=lanczos"
    if zoom or shake:
        z = zoom or "1"
        if shake:
            z = f"{z}+0.07*({shake})"
            s += "," + zoom_crop(ow, oh, z, f"({{sw}}-{{ow}})/2+18*sin(t*83)*({shake})",
                                 f"({{sh}}-{{oh}})/2+14*cos(t*71)*({shake})")
        else:
            s += "," + zoom_crop(ow, oh, z)
    if enhance in ("clean", "clean_face"):
        s += ",cas=0.3,eq=contrast=1.04:saturation=1.08"
    elif enhance == "hq":
        s += ",cas=0.75,eq=contrast=1.05:saturation=1.08"
    elif enhance == "sharp":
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
    """split, facefirst, letter or full: the game panel and the webcam, at 1080x1920. `face` is the webcam box
    (fractions; None for letter without inset); `punches` and `payoffs` are in Clip seconds."""
    r, effects = recipe, set(recipe.fx)
    punch_expr = between(punches) if punches else None
    shake = between([(p, p + 0.4) for p in payoffs]) if "shake" in effects and payoffs else None
    drift = 0.06 if "drift" in effects else 0.0
    zoom_game = f"1+{drift}*t/{max(g.duration, 1):.2f}+0.12*({punch_expr or 0})" if punch_expr or drift else None
    zoom_face = f"1+0.16*({punch_expr})" if punch_expr else None
    clean = r.enhance == "clean"

    def face_box(aspect):
        return fit_box(face[0] * src_w, face[1] * src_h, face[2] * src_w, face[3] * src_h, aspect, src_w, src_h)

    def pip(base, out, size, x, y, border=8, radius=40):
        mask = g.image(overlays.rounded_mask(g.work / f"mask_{size}.png", size, size, radius))
        plate = g.image(overlays.rounded_plate(g.work / f"plate_{size}.png", size + 2 * border, size + 2 * border,
                                               radius + border))
        pre, post = ("deblock=filter=strong:block=8,hqdn3d=4:3:8:8,", "cas=0.25") if clean else \
            ("", "unsharp=5:5:0.6:5:5:0")
        w, h, x0, y0 = face_box(1.0)
        cam, alpha, shaped, framed = (g.label(n) for n in ("cam", "alpha", "shaped", "framed"))
        g.add(f"[fs]crop={w}:{h}:{x0}:{y0},{pre}scale={size}:{size}:flags=lanczos,{post},format=rgba[{cam}];"
              f"[{mask}]format=gray[{alpha}];[{cam}][{alpha}]alphamerge[{shaped}]")
        g.add(f"[{base}][{plate}]overlay={x - border}:{y - border}[{framed}];[{framed}][{shaped}]overlay={x}:{y}[{out}]")

    if r.layout in ("split", "facefirst"):
        seam_y = seam(r)
        game_h = seam_y if r.layout == "split" else H - seam_y
        face_h = H - game_h
        g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs", "gp", crop_box(src_w, src_h, W / game_h, r.zoom, r.game_cx), W, game_h, zoom_game, shake,
                    enhance="clean" if clean else None, extra=r.game_eq))
        g.add(panel("fs", "fp", face_box(W / face_h), W, face_h, zoom_face, None, enhance="clean_face" if clean else "hq"))
        order = "[gp][fp]" if r.layout == "split" else "[fp][gp]"
        g.add(f"{order}vstack,drawbox=x=0:y={seam_y - 3}:w={W}:h=6:color=black:t=fill[base]")
    elif r.layout == "letter":
        top, gh = r.letter_y, r.letter_h
        inset = r.pip is not None
        if inset:
            g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs" if inset else "joined", "gp", crop_box(src_w, src_h, W / gh, r.zoom, r.game_cx), W, gh,
                    zoom_game, shake, enhance="clean" if clean else "sharp", extra=r.game_eq))
        last = "lt" if inset else "base"
        g.add(f"color=c=0x0a0a0c:s={W}x{H}:r={g.fps}:d={g.duration:.3f}[page];[page][gp]overlay=0:{top}[{last}]")
        if inset:
            p = {"size": 330, "x": 36, "y": top + 24, **r.pip}
            pip("lt", "base", p["size"], p["x"], p["y"])
    elif r.layout == "screen":
        top, ph = r.letter_y, r.letter_h
        inset = face is not None
        if inset:
            g.add("[joined]split=2[gs][fs]")
        cw, ch, cx, cy = crop = crop_box(src_w, src_h, W / ph, 1.0, 0.5)     # the whole screen, at the panel's shape
        view = f"[{'gs' if inset else 'joined'}]crop={cw}:{ch}:{cx}:{cy},"
        if r.zooms:
            left, top_, size = zoom_track(r.zooms, crop, src_w, src_h)
            view += zoom_crop(W, ph, f"1/({size})", f"min(({left})*{{sw}},{{sw}}-{{ow}})",
                              f"min(({top_})*{{sh}},{{sh}}-{{oh}})")
        else:
            view += f"scale={W}:{ph}:flags=lanczos"
        g.add(view + ",unsharp=5:5:0.5:5:5:0,setsar=1[gp]")
        last = "lt" if inset else "base"
        g.add(f"color=c=0x0a0a0c:s={W}x{H}:r={g.fps}:d={g.duration:.3f}[page];[page][gp]overlay=0:{top}[{last}]")
        if inset:                   # in the webcam's corner of the screen: it covers the small original
            size = (r.pip or {}).get("size", SCREEN_PIP)
            left, low = face[0] + face[2] / 2 < 0.5, face[1] + face[3] / 2 >= 0.5
            p = {"size": size, "x": 36 if left else W - 36 - size, "y": top + ph - size - 24 if low else top + 24,
                 **(r.pip or {})}
            pip("lt", "base", p["size"], p["x"], p["y"])
    else:
        g.add("[joined]split=2[gs][fs]")
        g.add(panel("gs", "gf", crop_box(src_w, src_h, W / H, r.zoom, r.game_cx), W, H, zoom_game, shake,
                    enhance="clean" if clean else "sharp", extra=r.game_eq))
        p = {**PIP, **(r.pip or {})}
        pip("gf", "base", p["size"], p["x"], p["y"])
    g.current = "base"


def talk_picture(g, recipe, picture, punches, payoffs):
    """center, auto or stack: the reframed picture (from content_engine.render), with punch-ins and shakes."""
    effects = set(recipe.fx)
    g.add(f"[joined]{picture}[talk]")
    punch_expr = between(punches) if punches else None
    shake = between([(p, p + 0.4) for p in payoffs]) if "shake" in effects and payoffs else None
    drift = 0.06 if "drift" in effects else 0.0
    if not punch_expr and not shake and not drift:
        g.current = "talk"
        return
    z = f"1+{drift}*t/{max(g.duration, 1):.2f}+0.12*({punch_expr or 0})" + (f"+0.07*({shake})" if shake else "")
    moved = zoom_crop(W, H, z, f"({{sw}}-{{ow}})/2+18*sin(t*83)*({shake})",
                      f"({{sh}}-{{oh}})/2+14*cos(t*71)*({shake})") if shake else zoom_crop(W, H, z)
    g.add(f"[talk]{moved},setsar=1[base]")
    g.current = "base"


def fonts_dir():
    """The subtitles renderer also looks in assets/fonts (Anton, a Profilo's font), when the path is safe to quote
    in a filtergraph; "" otherwise (render says so when it matters)."""
    path = str(overlays.FONTS)
    return f":fontsdir='{path}'" if not any(c in path for c in "':\\,;[]") else ""


def decorate(g, recipe, place, hide_at, payoffs, ass_name):
    """Over the picture: time-skip cards, the hook box or card, the logo, the payoff flash, the subtitles."""
    r = recipe
    for k, c in enumerate(r.cards):
        card = g.image(_still(g, f"card_{k}.png", overlays.time_card, c["text"], c.get("sub"), int(c.get("y", 1350)),
                              r.brand))
        at, dur, out = c["at"], c["dur"], g.label("tc")
        g.add(f"[{card}]format=rgba,fade=in:st={at:.3f}:d=0.08:alpha=1,fade=out:st={at + dur - 0.1:.3f}:d=0.1:alpha=1"
              f"[{out}a];[{g.current}][{out}a]overlay=0:0:enable='between(t,{at:.3f},{at + dur:.3f})'[{out}]")
        g.current = out
    hook_bottom = None
    if r.hook and r.hook_style in ("box", "card"):
        path = g.work / "hook.png"
        if r.hook_style == "box":
            _, hook_h = overlays.hook_box(path, r.hook, upper=r.upper, brand=r.brand)
        else:
            _, hook_h = overlays.hook_card(path, r.hook, r.channel, upper=r.upper, brand=r.brand)
        hook_bottom = place.hook_y + hook_h // 2
        hook, out = g.image(path), g.label("hk")
        g.add(f"[{hook}]format=rgba,fade=in:st=0:d=0.14:alpha=1,"
              f"scale=w='trunc(iw*(0.86+0.14*min(1,t/0.14))/2)*2':h=-2:eval=frame[{out}a];"
              f"[{g.current}][{out}a]overlay=x='(W-w)/2':y='{place.hook_y}-h/2':enable='lt(t,{hide_at:.3f})'[{out}]")
        g.current = out
    if r.logo:
        logo, out = g.image(r.logo["file"]), g.label("lg")
        x = W - 48 - place.logo_w if place.logo_right else (W - place.logo_w) // 2
        y = place.logo_y if place.logo_y is not None else (hook_bottom + 22 if hook_bottom else place.hook_y + 40)
        g.add(f"[{logo}]scale={place.logo_w}:-1[{out}a];[{g.current}][{out}a]overlay={x}:{y}[{out}]")
        g.current = out
    if "flash" in r.fx and payoffs:
        flash = "+".join(f"0.55*between(t,{p:.3f},{p + 0.05:.3f})+0.25*between(t,{p + 0.05:.3f},{p + FLASH_SECS:.3f})"
                         for p in payoffs)
        out = g.label("fl")
        g.add(f"[{g.current}]eq=brightness='{flash}':eval=frame[{out}]")
        g.current = out
    g.add(f"[{g.current}]ass={ass_name}{fonts_dir()},fps={g.fps},format=yuv420p[vout]")


def _still(g, name, draw, *args):
    path = g.work / name
    draw(path, *args)
    return path
