"""Pictures laid over the Clip, drawn with Pillow because the subtitles renderer cannot draw colour emoji:
the hook box, the hook card, the time-skip card, rounded masks and plates for the webcam inset.
Ported from wastedclips-studio (studio.py: layout_text, hook_box_png, transition_card_png, card_background)."""
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from content_engine.geometry import CLIP_H as H, CLIP_W as W

FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
ANTON = FONTS / "Anton-Regular.ttf"
RED, LIME, YELLOW, DARK = (230, 40, 50), (200, 255, 46), (255, 210, 63), (15, 15, 18)
WEIGHTS = {"Black": "black", "ExtraBold": "extrabold", "Bold": "bold", "Medium": "medium"}


BOX = (255, 212, 0)          # the box of the final question and the CTA, the type of the time-skip cards


@dataclass(frozen=True)
class Brand:
    """How a client's Clips look (the Stile of its Profilo): the accent colour (hook word, card ring, the word of
    the boxed subtitles), the highlight colour (the word of the other subtitles, the kinetic hook), the box colour
    (final question, CTA, time-skip cards) and the font family of the hook and the subtitles."""
    accent: tuple = RED
    highlight: tuple = LIME
    box: tuple = BOX
    font: str = "Inter"


@lru_cache(maxsize=None)
def _asset_fonts():
    """The fonts shipped in assets/fonts, by lower-case family name."""
    found = {}
    for path in sorted(FONTS.glob("*.[ot]tf")):
        found.setdefault(ImageFont.truetype(str(path), 10).getname()[0].lower(), path)
    return found


def shipped(family):
    """True for a family that only assets/fonts has (not installed on the system)."""
    return family.lower() in _asset_fonts()


def is_variable(family):
    """A variable font (one file, every weight): Pillow and the subtitles renderer would both draw its thinnest."""
    try:
        ImageFont.truetype(_font_file(family, "Black"), 10).get_variation_names()
        return True
    except OSError:
        return False


def font_family(name):
    """The family as the font itself writes it ("inter" -> "Inter"), or None when it is neither in assets/fonts nor
    installed (fontconfig would quietly give another font)."""
    path = _font_file(name, "Black")
    if not path:
        return None
    family = ImageFont.truetype(path, 10).getname()[0]
    return family if family.lower() == name.strip().lower() else None


def face_name(family, weight):
    """The full name of the face drawn for `weight` ("Inter Black", "Anton"): the subtitles ask for the same one.
    Without fontconfig, the name as written ("Inter Black")."""
    path = _font_file(family, weight)
    if not path:
        return f"{family} {weight}"
    name, style = ImageFont.truetype(path, 10).getname()
    return name if style == "Regular" else f"{name} {style}"


@lru_cache(maxsize=None)
def _font_file(family, weight=None):
    if family.lower() in _asset_fonts():
        return str(_asset_fonts()[family.lower()])
    pattern = f"{family}:{WEIGHTS[weight]}" if weight else family
    r = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True)
    return r.stdout.strip()


@lru_cache(maxsize=None)
def font(weight, size, family="Inter"):
    return ImageFont.truetype(_font_file(family, weight), size)


_EMOJI = {}


def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF


def emoji_image(ch, height):
    if "font" not in _EMOJI:
        _EMOJI["font"] = ImageFont.truetype(_font_file("Noto Color Emoji"), 109)   # its only bitmap size
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4, 4), ch, font=_EMOJI["font"], embedded_color=True)
    box = im.getbbox()
    if not box:
        return None
    im = im.crop(box)
    return im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)


def breaks(text):
    """Line breaks as one character: a real one, a typed \\n or the subtitles' \\N."""
    return text.replace("\r\n", "\n").replace("\\N", "\n").replace("\\n", "\n")


def parse_words(text, upper):
    """'he *crashed*💀 twice' -> [(word, accent)]; *word* marks the accent colour (an emoji or punctuation after
    it does not matter); a line break stays as its own token; a lone asterisk is dropped."""
    out = []
    for line_no, line in enumerate(breaks(text).split("\n")):
        if line_no:
            out.append(("\n", False))
        for raw in line.replace("\ufe0f", "").replace("\u200d", "").split():
            bare = "".join(c for c in raw if not is_emoji(c)).rstrip("!?.,'")
            acc = len(bare) > 2 and bare.startswith("*") and bare.endswith("*")
            # the accent's two asterisks go; an asterisk inside a word stays (a censored F*CK)
            word = raw[1:].replace("*", "", 1) if acc else raw
            word = word if word.strip("*") else ""
            if word:
                out.append((word.upper() if upper else word, acc))
    return out



def _runs(word):
    """A word split into text and emoji pieces."""
    out, cur = [], ""
    for ch in word:
        if is_emoji(ch):
            if cur:
                out.append((cur, False))
                cur = ""
            out.append((ch, True))
        else:
            cur += ch
    if cur:
        out.append((cur, False))
    return out


def _word_width(word, f, size):
    return sum(size * 1.08 if e else f.getlength(r) for r, e in _runs(word))


def _wrap(text, f, size, max_w, upper):
    space = f.getlength(" ")
    lines, cur, cur_w = [], [], 0.0
    for word, acc in parse_words(text, upper):
        if word == "\n":
            lines.append((cur, cur_w))
            cur, cur_w = [], 0.0
            continue
        ww = _word_width(word, f, size)
        if cur and cur_w + space + ww > max_w:
            lines.append((cur, cur_w))
            cur, cur_w = [], 0.0
        cur_w += (space if cur else 0) + ww
        cur.append((word, acc, ww))
    if cur or not lines:
        lines.append((cur, cur_w))
    return [ln for ln in lines if ln[0]] or lines[:1]


def layout_text(text, f, size, max_w, upper=False):
    """Greedy wrap, then the narrowest width with the same number of lines, so the lines come out even."""
    lines = _wrap(text, f, size, max_w, upper)
    if len(lines) > 1 and "\n" not in breaks(text):
        lo, hi = max(lw for _, lw in lines) / len(lines), max_w
        while hi - lo > 4:
            mid = (lo + hi) / 2
            if len(_wrap(text, f, size, mid, upper)) == len(lines):
                hi = mid
            else:
                lo = mid
        lines = _wrap(text, f, size, hi, upper)
    return lines


def draw_lines(im, lines, f, size, x, y, color, accent, align="center", box_w=None, line_h=None):
    d = ImageDraw.Draw(im)
    asc, _ = f.getmetrics()
    line_h = line_h or round(size * 1.18)
    space = f.getlength(" ")
    for words, lw in lines:
        cx = x + ((box_w - lw) / 2 if align == "center" else 0)
        for i, (word, acc, _) in enumerate(words):
            if i:
                cx += space
            for r, e in _runs(word):
                if e:
                    eh = round(size * 0.98)
                    em = emoji_image(r, eh)
                    if em:
                        im.paste(em, (round(cx + size * 0.04), round(y + asc - eh * 0.9)), em)
                    cx += size * 1.08
                else:
                    d.text((cx, y), r, font=f, fill=accent if acc else color)
                    cx += f.getlength(r)
        y += line_h
    return y


def hook_box(path, text, upper=True, brand=Brand(), size=60, max_w=900, pad=(34, 20), radius=26):
    """White rounded box, black type, the *accent* word in the accent colour. Returns its size."""
    f = font("Black" if upper else "ExtraBold", size, brand.font)
    lines = layout_text(text, f, size, max_w, upper=upper)
    line_h = round(size * 1.16)
    bw = round(max(lw for _, lw in lines)) + pad[0] * 2
    bh = line_h * len(lines) + pad[1] * 2
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, bw - 1, bh - 1), radius, fill=(255, 255, 255, 255))
    draw_lines(im, lines, f, size, pad[0], pad[1] - round(size * 0.04), (0, 0, 0), brand.accent,
               box_w=bw - pad[0] * 2, line_h=line_h)
    im.save(path)
    return bw, bh


def avatar(channel, size, brand=Brand()):
    """The channel's picture, or its initials on a dark disc with a ring in the accent colour."""
    if channel.get("avatar"):
        im = Image.open(channel["avatar"]).convert("RGBA").resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        im.putalpha(mask)
        return im
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(14, 14, 16, 255))
    d.ellipse((3, 3, size - 4, size - 4), outline=tuple(brand.accent) + (255,), width=max(3, size // 26))
    initials = "".join(w[0] for w in channel.get("name", "?").split()[:2]).upper() or "?"
    if len(initials) == 1 and len(channel.get("name", "")) > 1:
        initials = channel["name"][:2].upper()
    f = font("Black", int(size * 0.4), brand.font)
    d.text((size / 2, size / 2), initials, font=f, fill=(255, 255, 255, 255), anchor="mm")
    return im


def hook_card(path, text, channel, upper=False, brand=Brand(), width=984, pad=32, radius=30):
    """A post-like card: the channel's picture, name and handle, then the hook. Returns its size."""
    bg, fg, grey, accent = (255, 255, 255), DARK, (105, 105, 112), brand.accent
    size, av = 54, 84
    f = font("ExtraBold", size, brand.font)
    lines = layout_text(text, f, size, width - 2 * pad, upper=upper)
    line_h = round(size * 1.22)
    height = pad + av + 22 + line_h * len(lines) + pad - round(size * 0.1)
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, width - 1, height - 1), radius, fill=bg + (255,))
    pic = avatar(channel, av, brand)
    im.paste(pic, (pad, pad), pic)
    d.text((pad + av + 20, pad + 6), channel.get("name", ""), font=font("Bold", 38, brand.font), fill=fg)
    d.text((pad + av + 20, pad + 50), channel.get("handle", ""), font=font("Medium", 30, brand.font), fill=grey)
    draw_lines(im, lines, f, size, pad, pad + av + 22, fg, accent, align="left", line_h=line_h)
    im.save(path)
    return width, height


def time_card(path, text, sub=None, y=1350, brand=Brand()):
    """Our own time-skip card ("2 MINUTES LATER..."): black frame, big condensed type."""
    im = Image.new("RGBA", (W, H), (8, 8, 10, 255))
    d = ImageDraw.Draw(im)
    size = 150
    while size > 70:
        f = ImageFont.truetype(str(ANTON), size)
        if d.textlength(text, font=f) <= W - 120:
            break
        size -= 6
    d.text((W // 2, y), text, font=f, fill=tuple(brand.box), anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
    if sub:
        d.text((W // 2, y + size // 2 + 60), sub, font=font("Bold", 46, brand.font), fill=(235, 235, 235),
               anchor="mm")
    im.save(path)


def rounded_mask(path, w, h, r):
    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    im.save(path)
    return path


def rounded_plate(path, w, h, r):
    """The white border behind the webcam inset."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=(255, 255, 255, 255))
    im.save(path)
    return path
