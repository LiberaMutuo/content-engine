"""Everything written with the subtitles renderer (ASS, burned in by ffmpeg/libass): word-by-word captions in
four styles, the kinetic hook, the Note, the final question, the CTA and the paid-partnership line.
Ported from wastedclips-studio (studio.py: ASS_HEAD, chunks, caption_events, kinetic_events; make_clip.py:
clean_words, emphasize)."""
import re

from content_engine.geometry import CLIP_H as H, CLIP_W as W
from content_engine import overlays
from content_engine.overlays import Brand, breaks, face_name, is_emoji, parse_words
from content_engine.timeline import Timeline

CAPTION_Y = 1300
def ass_colour(rgb):
    """An RGB colour as ASS writes it: &HBBGGRR&."""
    r, g, b = rgb
    return f"&H{b:02X}{g:02X}{r:02X}&"


LIME = ass_colour(overlays.LIME)
CAPTION_STYLES = ("pop", "karaoke", "clean", "boxed")
STYLE_NAMES = {"pop": "Pop", "karaoke": "Kara", "clean": "Clean", "boxed": "Boxed"}
STYLE_LINES = [   # Name, font weight, then the fields after Fontname; {box} is the Brand's box colour
    ("Pop", "Black", "88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,9,0,5,60,60,0,1"),
    ("Kara", "Black", "78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,8,3,5,70,70,0,1"),
    ("Clean", "ExtraBold", "66,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,2,4,5,80,80,0,1"),
    ("Boxed", "Black", "54,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,14,0,5,120,120,0,1"),
    ("Kin", "Black", "96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,-1,0,1,7,4,7,0,0,0,1"),
    ("CTA", "Black", "62,&H00000000,&H00000000,{box},{box},0,0,0,0,100,100,0,0,3,18,0,5,90,90,0,1"),
    ("Ad", "Black", "42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H50000000,0,0,0,0,100,100,1,0,3,12,0,7,0,0,0,1"),
    ("Note", "ExtraBold", "60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,0,0,0,0,100,100,0,0,1,5,3,5,80,80,0,1"),
]


def header(brand=Brand()):
    """The ASS header: every style asks for the face the hook is drawn with ("Inter Black", "Anton"), never a
    synthetic bold; the final question and the CTA sit on the Brand's box colour."""
    box = "&H00" + ass_colour(brand.box)[2:-1]
    styles = [f"Style: {name},{face_name(brand.font, weight)}," + rest.format(box=box)
              for name, weight, rest in STYLE_LINES]
    return ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
            "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding",
            *styles, "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]


HEADER = header()

PROFANITY = {"SHIT": "SH*T", "FUCK": "F*CK", "FUCKING": "F*CKING", "ASS": "A**", "BITCH": "B*TCH", "DAMN": "D*MN",
             "CAZZO": "C*ZZO", "MERDA": "M*RDA", "STRONZO": "STR*NZO", "VAFFANCULO": "VAFF*NCULO"}
NOT_EMPHASIZED = {"THE", "AND", "THAT", "THIS", "WITH", "WHAT", "JUST", "LIKE", "HAVE", "YOURE", "THEY", "THERE",
                  "THEYRE", "WHERE", "CHE", "PER", "UNA", "NON", "CON", "SONO", "QUESTO", "QUESTA", "ANCHE",
                  "PERCHÉ"}      # without apostrophes: the score compares words without them
CHUNKING = {"pop": (3, 18), "karaoke": (4, 22), "clean": (2, 14), "boxed": (5, 26)}   # words, characters


def clip_words(words, segments, min_inside=0.5):
    """Trascrizione words in Clip seconds (see Timeline.words)."""
    return Timeline(segments).words(words, min_inside)


def _key(word):
    """A word as fixes and the swear list know it: letters, digits, apostrophes and asterisks, upper case."""
    return re.sub(r"[^\w'*]", "", word).upper()


def clean_words(words, fixes):
    """Join split contractions ("y" + "'all"), apply the Ricetta's `fixes` (a word -> its replacement, "_" to
    drop it; punctuation in a key does not matter) and hide swear words, also inside a contraction ("fuck'em").
    Punctuation around a word stays where it was. Fixes win over the swear list, so a word can be kept as it is."""
    fixes = {_key(k): v for k, v in fixes.items()}
    merged = []
    for s, e, tok in words:
        if tok.startswith("'") and merged:
            p0, _, ptok = merged[-1]
            merged[-1] = [p0, e, ptok + tok]
        else:
            merged.append([s, e, tok])
    out = []
    for s, e, tok in merged:
        before, core, after = re.match(r"^([^\w*']*)(.*?)([^\w*']*)$", tok).groups()
        key = _key(core)
        if key in fixes:
            if fixes[key] == "_":
                continue
            tok = before + fixes[key] + after
        else:
            parts = core.split("'")
            hidden = [PROFANITY.get(part.upper(), part) for part in parts]
            if hidden != parts:
                tok = before + "'".join(hidden).upper() + after
        out.append([s, e, tok])
    return out


def chunks(words, cuts=(), max_words=3, max_len=18, max_gap=0.6, upper=True):
    """Group words into short caption lines: at most `max_words` words and `max_len` characters, split on pauses,
    punctuation and the `cuts` between Segmenti (Clip seconds), so a line never mixes words from two sides of a
    cut. Each chunk lasts until the next one starts (min 0.35 s). Returns (start, end, text, tokens)."""
    groups, cur = [], []
    for w in words:
        if cur:
            text_len = len(" ".join(x[2] for x in cur + [w]))
            crosses_cut = any(cur[-1][0] < c <= w[0] for c in cuts)
            if (crosses_cut or len(cur) >= max_words or w[0] - cur[-1][1] > max_gap or text_len > max_len
                    or re.search(r"[.!?,]$", cur[-1][2])):
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    res = []
    for i, g in enumerate(groups):
        start, end = g[0][0], g[-1][1]
        if i + 1 < len(groups):
            end = min(max(end, start + 0.35), groups[i + 1][0][0])
        tokens = [(a, b, re.sub(r"[,.;:]+$", "", t).upper() if upper else re.sub(r"[,.;:]+$", "", t))
                  for a, b, t in g]
        res.append((start, end, " ".join(t for _, _, t in tokens), tokens))
    return res


def escape(text):
    """Text safe for an ASS event: braces would open override tags, a lone backslash an escape.
    Real line breaks and the ASS break \\N are kept as \\N."""
    text = breaks(text)
    text = text.replace("\\", "").replace("{", "(").replace("}", ")")
    return text.replace("\n", "\\N")


def emphasize(escaped, colour=LIME, back="&HFFFFFF&"):
    """The most important word of a caption line in the accent colour (longest, numbers first)."""
    words = escaped.split(" ")
    if len(words) < 2:
        return escaped

    def score(w):
        core = re.sub(r"[^A-Z0-9À-ſ*]", "", w)
        if not core or core in NOT_EMPHASIZED:
            return -1
        return len(core) + (4 if re.search(r"\d", core) or core in ("GTA", "WASTED", "FAILED") else 0)
    best = max(range(len(words)), key=lambda i: score(words[i]))
    if score(words[best]) < 4:
        return escaped
    words[best] = f"{{\\c{colour}}}{words[best]}{{\\c{back}}}"
    return " ".join(words)


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def caption_events(style, words, cap_y, until, cuts=(), brand=Brand()):
    """Word-by-word captions in one of CAPTION_STYLES, none from `until` on (the final question). The emphasized
    word is in the Brand's highlight colour (accent colour on the white boxes)."""
    highlight, accent = ass_colour(brand.highlight), ass_colour(brand.accent)
    words = [w for w in words if w[0] < until]
    max_words, max_len = CHUNKING[style]
    name, pos = STYLE_NAMES[style], f"\\pos({W // 2},{cap_y})"
    ev = []
    for s, e, text, tokens in chunks(words, cuts, max_words, max_len, upper=style != "clean"):
        e = min(e, until)
        if style == "pop":
            pop = f"{{{pos}\\fscx90\\fscy90\\t(0,80,\\fscx100\\fscy100)}}"
            ev.append((1, s, e, name, pop + emphasize(escape(text), highlight)))
        elif style == "karaoke":
            for i, (ws, _, _) in enumerate(tokens):
                stop = tokens[i + 1][0] if i + 1 < len(tokens) else e
                line = " ".join(f"{{\\c{highlight}}}{escape(t)}{{\\c&HFFFFFF&}}" if j == i else escape(t)
                                for j, (_, _, t) in enumerate(tokens))
                ev.append((1, ws, min(stop, until), name, f"{{{pos}}}" + line))
        elif style == "clean":
            ev.append((1, s, e, name, f"{{{pos}\\fad(60,0)}}" + escape(text).lower()))
        else:
            ev.append((1, s, e, name, f"{{{pos}}}" + emphasize(escape(text), accent, "&H000000&")))
    return ev


def kinetic_events(text, until, brand=Brand(), x0=64, y0=330, x1=48, y1=176, hold=2.8, shrink=0.5):
    """The kinetic hook: words land one by one in a big stack, then the stack shrinks into the top-left corner.
    Emoji are left out (the subtitles renderer cannot draw them)."""
    words = [("".join(c for c in w if not is_emoji(c)), a) for w, a in parse_words(text, True) if w != "\n"]
    words = [(w, a) for w, a in words if w]
    if not words:
        return []
    if not any(a for _, a in words):
        i = max(range(len(words)), key=lambda k: len(words[k][0]))
        words[i] = (words[i][0], True)
    lines, cur = [], []
    for w, a in words:
        if a:
            if cur:
                lines.append((" ".join(cur), False))
                cur = []
            lines.append((w, True))
        else:
            cur.append(w)
            if len(" ".join(cur)) >= 9:
                lines.append((" ".join(cur), False))
                cur = []
    if cur:
        lines.append((" ".join(cur), False))
    ev, y = [], y0
    for i, (txt, acc) in enumerate(lines):
        size = 172 if acc else 98
        start = 0.08 + i * 0.16
        h_ms = int((hold - start) * 1000)
        ty = round(y1 + (y - y0) * shrink)
        colour = f"\\c{ass_colour(brand.highlight)}" if acc else ""
        tags = (f"{{\\an7\\fs{size}{colour}\\move({x0},{y},{x1},{ty},{h_ms},{h_ms + 260})"
                f"\\fscx125\\fscy125\\t(0,130,\\fscx100\\fscy100)"
                f"\\t({h_ms},{h_ms + 260},\\fscx{int(shrink * 100)}\\fscy{int(shrink * 100)})}}")
        ev.append((3, start, until, "Kin", tags + escape(txt)))
        y += round(size * 0.9)
    return ev


def note_event(note, y):
    return (5, note["from"], note["to"], "Note", f"{{\\pos({W // 2},{y})\\fad(120,120)}}" + escape(note["text"]))


def cue_event(text, start, end, y):
    """The final question or the CTA: black type on the Brand's box colour (yellow by default)."""
    return (4, start, end, "CTA", f"{{\\pos({W // 2},{y})\\fad(150,0)}}" + escape(text))


def ad_event(y, secs=3.0):
    """The paid-partnership line in the first seconds (Content Rewards terms, FTC)."""
    return (6, 0.0, secs, "Ad", f"{{\\pos(44,{y})\\fad(0,200)}}AD · PAID PARTNERSHIP")


def write_ass(path, events, brand=Brand()):
    lines = header(brand)
    for layer, s, e, style, text in sorted(events, key=lambda ev: (ev[1], ev[0])):
        if e > s:
            lines.append(f"Dialogue: {layer},{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
