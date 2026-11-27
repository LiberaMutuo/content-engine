"""Captions and hook as an ASS subtitle file, burned into the Clip by ffmpeg/libass.
Chunking ported from wastedclips-studio (studio.py: chunks)."""
import re

from content_engine.geometry import CLIP_H as H, CLIP_W as W
CAPTION_Y = 1300
HOOK_Y = 250
ACCENT = "&H3B30FF&"         # ASS colours are &HBBGGRR&: this is RGB #FF303B
HOOK_TEXT = "&H111111&"

HEADER = [
    "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
    "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
    "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
    "MarginR, MarginV, Encoding",
    "Style: Caption,Inter Black,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,9,0,5,60,60,0,1",
    "Style: Hook,Inter Black,62,&H00111111,&H00111111,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,22,0,8,90,90,0,1",
    "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
]


def clip_words(words, segments, min_inside=0.5):
    """Map Trascrizione words [start, end, text] from Sorgente time to Clip time.
    A word enters a Segmento when at least `min_inside` of it falls inside; it is clamped to the Segmento."""
    out, offset = [], 0.0
    for a, b in segments:
        for s, e, text in words:
            inside = min(e, b) - max(s, a)
            length = e - s
            if (length <= 0 and a <= s <= b) or (length > 0 and inside >= min_inside * length):
                out.append([round(offset + max(s, a) - a, 3), round(offset + min(e, b) - a, 3), text])
        offset += b - a
    return out


def chunks(words, cuts=(), max_words=3, max_len=18, max_gap=0.6):
    """Group words into short caption lines: at most `max_words` words and `max_len` characters,
    split on pauses, punctuation and the `cuts` between Segmenti (Clip time), so a line never mixes
    words from two sides of a cut. Each chunk lasts until the next one starts (min 0.35 s)."""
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
        text = " ".join(re.sub(r"[,.;:]+$", "", t).upper() for _, _, t in g)
        res.append((start, end, text))
    return res


def escape(text):
    """Text safe for an ASS event: braces would open override tags, a lone backslash an escape.
    Real line breaks and the ASS break \\N are kept as \\N."""
    text = text.replace("\r\n", "\n").replace("\\N", "\n").replace("\\n", "\n")
    text = text.replace("\\", "").replace("{", "(").replace("}", ")")
    return text.replace("\n", "\\N")


def accent(text):
    """*word* -> the word in the accent colour, asterisks removed."""
    return re.sub(r"\*([^*]+)\*", lambda m: f"{{\\c{ACCENT}}}{m.group(1)}{{\\c{HOOK_TEXT}}}", text)


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(path, words, hook, duration, cuts=(), caption_y=CAPTION_Y):
    """Write the ASS file: the hook on top for the whole Clip, then the captions (never across `cuts`) at
    height `caption_y` (the seam between the panels when two people are stacked)."""
    events = []
    if hook:
        events.append((0, 0.0, duration, "Hook", f"{{\\pos({W // 2},{HOOK_Y})}}" + accent(escape(hook))))
    for s, e, text in chunks(words, cuts):
        events.append((1, s, min(e, duration), "Caption", f"{{\\pos({W // 2},{caption_y})}}" + escape(text)))
    lines = list(HEADER)
    for layer, s, e, style, text in sorted(events, key=lambda ev: (ev[1], ev[0])):
        if e > s:
            lines.append(f"Dialogue: {layer},{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
