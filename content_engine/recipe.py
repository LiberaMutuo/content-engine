"""The Ricetta: one JSON file describing one Clip (format in docs/adr/0005). Loaded and checked here, with
errors in plain Italian."""
import json
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.captions import CAPTION_STYLES
from content_engine.errors import RecipeError
from content_engine.ids import is_valid_id
from content_engine.sfx import PACKS
from content_engine.timeline import Timeline

RIGHTS = ("campagna", "cliente", "proprio")
TALK_LAYOUTS = ("center", "auto", "stack")
GAME_LAYOUTS = ("split", "letter", "full")
LAYOUTS = TALK_LAYOUTS + GAME_LAYOUTS
HOOK_STYLES = ("box", "card", "kinetic")
FX = ("punch", "shake", "flash", "drift")
KNOWN_KEYS = {"id", "source", "rights", "segments", "hook", "language", "transcript", "reframe", "layout",
              "hook_style", "hook_upper", "hook_y", "captions", "cap_y", "face", "game_cx", "zoom", "game_eq",
              "enhance", "seam", "letter_y", "letter_h", "pip", "fps", "logo", "beats", "fx", "sfx", "notes", "ask",
              "cta", "cta_secs", "cards", "fixes", "ad", "ad_y", "channel", "voice_focus", "game_bed"}


@dataclass
class Recipe:
    id: str
    source: str                 # reference to the Fonte, resolved to a Sorgente by content_engine.sources
    base_dir: Path              # the Ricetta's folder: relative paths start here
    rights: str
    segments: list              # [start, end] or [start, end, speed], Sorgente seconds
    hook: str = ""
    language: str | None = None
    transcript: Path | None = None
    layout: str = "center"
    hook_style: str = "box"
    hook_upper: bool = True
    hook_y: int | None = None
    captions: str = "pop"
    cap_y: int | None = None
    face: list | None = None     # webcam box, fractions of the frame; None: found by YuNet
    game_cx: float = 0.5
    zoom: float = 1.0
    game_eq: str | None = None
    enhance: str | None = None
    seam: int = 1010
    letter_y: int = 650
    letter_h: int = 940
    pip: dict | None = None
    fps: int | None = None
    logo: dict | None = None     # {"file": Path, "w", "y"}
    beats: dict = field(default_factory=lambda: {"punch": [], "payoff": []})
    fx: list = field(default_factory=list)
    sfx: str = "none"
    notes: list = field(default_factory=list)
    ask: dict | None = None
    cta: str = ""
    cta_secs: float = 2.5
    cards: list = field(default_factory=list)
    fixes: dict = field(default_factory=dict)
    ad: bool = False
    ad_y: int | None = None
    channel: dict = field(default_factory=lambda: {"name": "", "handle": ""})
    voice_focus: bool = True
    game_bed: float = 0.4
    ignored: list = field(default_factory=list)     # keys the engine does not use (yet)

    @property
    def timeline(self):
        return Timeline(self.segments)

    @property
    def duration(self):
        return self.timeline.duration

    @property
    def reframe(self):
        """The talk layouts' old name (ticket 04)."""
        return self.layout


def rights_problem(rights):
    """The message for a missing or wrong base dei diritti."""
    if rights in (None, ""):
        return ("manca la base dei diritti: indica campagna, cliente o proprio "
                "(\"rights\" nella ricetta, --diritti nella shortlist). Senza diritti il motore non lavora.")
    return f"base dei diritti non valida: {rights!r}. Valori ammessi: {', '.join(RIGHTS)}."


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_segment(seg):
    ok = (isinstance(seg, (list, tuple)) and len(seg) in (2, 3)
          and all(_is_number(t) for t in seg[:2]) and 0 <= seg[0] < seg[1])
    if not ok:
        raise RecipeError(f"segmento non valido: {seg!r} (serve [inizio, fine] in secondi, con inizio < fine, "
                          "oppure [inizio, fine, velocità])")
    return [float(seg[0]), float(seg[1])] + list(seg[2:])


class _Fields:
    """Reads one Ricetta's fields with their defaults; every wrong value stops with the field's name."""

    def __init__(self, data, base_dir):
        self.data, self.base_dir = data, base_dir

    def fail(self, key, why):
        raise RecipeError(f"\"{key}\" non valido: {self.data.get(key)!r}. {why}")

    def choice(self, key, choices, default):
        v = self.data.get(key, default)
        if v not in choices:
            self.fail(key, f"Valori ammessi: {', '.join(str(c) for c in choices if c is not None)}.")
        return v

    def number(self, key, default, lo=None, hi=None, integer=False):
        v = self.data.get(key, default)
        if v is None:
            return None
        if not _is_number(v) or (lo is not None and v < lo) or (hi is not None and v > hi):
            limits = f" tra {lo:g} e {hi:g}" if lo is not None and hi is not None else (
                f" da {lo:g} in su" if lo is not None else "")
            self.fail(key, f"Serve un numero{limits}.")
        return int(round(v)) if integer else float(v)

    def flag(self, key, default):
        v = self.data.get(key, default)
        if not isinstance(v, bool):
            self.fail(key, "Serve true o false.")
        return v

    def text(self, key, default=""):
        v = self.data.get(key, default)
        if v is None:
            return None
        if not isinstance(v, str):
            self.fail(key, "Serve un testo.")
        return v

    def file(self, key, value):
        path = (self.base_dir / str(value)).resolve()
        if not path.is_file():
            raise RecipeError(f"\"{key}\": file non trovato: {path}")
        return path


def _face(f):
    v = f.data.get("face")
    if v is None:
        return None
    ok = (isinstance(v, list) and len(v) == 4 and all(_is_number(x) for x in v) and v[0] >= 0 and v[1] >= 0
          and v[2] > 0 and v[3] > 0 and v[0] + v[2] <= 1.001 and v[1] + v[3] <= 1.001)
    if not ok:
        f.fail("face", "Serve [x, y, larghezza, altezza] della webcam in frazioni del fotogramma (da 0 a 1).")
    return [float(x) for x in v]


def _timed(f, key, items, need, check):
    if not isinstance(items, list):
        f.fail(key, "Serve un elenco [{...}, ...].")
    out = []
    for item in items:
        if not isinstance(item, dict) or any(k not in item for k in need) or not check(item):
            raise RecipeError(f"\"{key}\": elemento non valido: {item!r} (servono {', '.join(need)})")
        out.append(dict(item))
    return out


def _notes(f):
    def ok(n):
        return (_is_number(n["from"]) and _is_number(n["to"]) and 0 <= n["from"] < n["to"]
                and isinstance(n["text"], str) and n["text"].strip() and _is_number(n.get("y", 0)))
    return _timed(f, "notes", f.data.get("notes", []), ("from", "to", "text"), ok)


def _cards(f):
    def ok(c):
        return (_is_number(c["at"]) and c["at"] >= 0 and _is_number(c.get("dur", 1.0)) and c.get("dur", 1.0) > 0
                and isinstance(c["text"], str) and c["text"].strip())
    cards = _timed(f, "cards", f.data.get("cards", []), ("at", "text"), ok)
    for c in cards:
        c.setdefault("dur", 1.0)
    return cards


def _ask(f):
    v = f.data.get("ask")
    if v is None:
        return None
    if not isinstance(v, dict) or not isinstance(v.get("text"), str) or not v["text"].strip() \
            or not _is_number(v.get("secs", 1.6)) or not 0.5 <= v.get("secs", 1.6) <= 5:
        f.fail("ask", "Serve {\"text\": \"LA DOMANDA?\", \"secs\": 1.6} (secs da 0,5 a 5).")
    return {"text": v["text"], "secs": float(v.get("secs", 1.6))}


def _beats(f):
    v = f.data.get("beats", {})
    if not isinstance(v, dict):
        f.fail("beats", "Serve {\"punch\": [[inizio, fine]], \"payoff\": [secondo]}.")
    punch, payoff = v.get("punch", []), v.get("payoff", [])
    ok = (isinstance(punch, list) and isinstance(payoff, list)
          and all(isinstance(p, list) and len(p) == 2 and all(_is_number(x) for x in p) and 0 <= p[0] < p[1]
                  for p in punch)
          and all(_is_number(p) and p >= 0 for p in payoff))
    if not ok:
        f.fail("beats", "Serve {\"punch\": [[inizio, fine]], \"payoff\": [secondo]} in secondi del sorgente.")
    return {"punch": [[float(a), float(b)] for a, b in punch], "payoff": [float(p) for p in payoff]}


def _fx(f):
    v = f.data.get("fx", [])
    if not isinstance(v, list) or any(x not in FX for x in v):
        f.fail("fx", f"Serve un elenco con {', '.join(FX)}.")
    return list(v)


def _logo(f):
    v = f.data.get("logo")
    if v is None:
        return None
    if not isinstance(v, dict) or "file" not in v:
        f.fail("logo", "Serve {\"file\": \"logo.png\", \"w\": 380, \"y\": 176}.")
    out = {"file": f.file("logo", v["file"])}
    for k in ("w", "y"):
        if k in v:
            if not _is_number(v[k]) or v[k] < 0:
                f.fail("logo", f"\"{k}\" deve essere un numero di pixel.")
            out[k] = int(v[k])
    return out


def _pip(f):
    v = f.data.get("pip")
    if v is None:
        return None
    if not isinstance(v, dict) or not all(_is_number(v.get(k, 0)) and v.get(k, 0) >= 0 for k in ("size", "x", "y")):
        f.fail("pip", "Serve {\"size\": 330, \"x\": 36, \"y\": 674} in pixel.")
    return {k: int(v[k]) for k in ("size", "x", "y") if k in v}


def _channel(f):
    v = f.data.get("channel", {})
    if not isinstance(v, dict) or not all(isinstance(v.get(k, ""), str) for k in ("name", "handle", "avatar")):
        f.fail("channel", "Serve {\"name\": \"WastedClips\", \"handle\": \"@wastedclips79\", \"avatar\": \"file.png\"}.")
    out = {"name": v.get("name", ""), "handle": v.get("handle", "")}
    if v.get("avatar"):
        out["avatar"] = f.file("channel", v["avatar"])
    return out


def _fixes(f):
    v = f.data.get("fixes", {})
    if not isinstance(v, dict) or not all(isinstance(k, str) and isinstance(x, str) for k, x in v.items()):
        f.fail("fixes", "Serve {\"PAROLA\": \"SOSTITUTO\"} (\"_\" toglie la parola).")
    return dict(v)


def _layout(f):
    if "layout" in f.data:
        return f.choice("layout", LAYOUTS, "center")
    v = f.data.get("reframe", "center")
    if v not in LAYOUTS:
        raise RecipeError(f"\"layout\" (o \"reframe\") non valido: {v!r}. Valori: {', '.join(LAYOUTS)} "
                          "(center = ritaglio al centro, auto = segue il volto o chi parla, stack = due persone una "
                          "sopra l'altra; split, letter, full = gioco con webcam)")
    return v


def load_recipe(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RecipeError(f"ricetta non trovata: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RecipeError(f"la ricetta {path.name} non è un JSON valido: {e}")
    if not isinstance(data, dict):
        raise RecipeError(f"la ricetta {path.name} deve essere un oggetto JSON {{...}}")

    rights = data.get("rights")
    if rights not in RIGHTS:
        raise RecipeError(rights_problem(rights))
    clip_id = data.get("id")
    if not is_valid_id(clip_id):
        raise RecipeError(f"\"id\" non valido: {clip_id!r} (solo lettere, numeri, _ e -, senza spazi né /)")
    if not data.get("source"):
        raise RecipeError("nella ricetta manca \"source\" (il file video di partenza)")
    segments = data.get("segments")
    if not isinstance(segments, list) or not segments:
        raise RecipeError("nella ricetta non c'è nessun segmento (\"segments\": [[inizio, fine], ...])")
    segments = [_check_segment(s) for s in segments]
    Timeline(segments)                                  # checks the speeds
    base_dir = path.parent.resolve()
    f = _Fields(data, base_dir)
    language = f.text("language", None)
    if language is not None:
        from content_engine.transcript import check_language
        check_language(language)
    transcript = f.text("transcript", None)
    cta = f.text("cta", "")
    return Recipe(
        id=clip_id, source=str(data["source"]), base_dir=base_dir, rights=rights, segments=segments,
        hook=f.text("hook", ""), language=language,
        transcript=(path.parent / transcript).resolve() if transcript else None, layout=_layout(f),
        hook_style=f.choice("hook_style", HOOK_STYLES, "box"), hook_upper=f.flag("hook_upper", True),
        hook_y=f.number("hook_y", None, 0, 1920, integer=True),
        captions=f.choice("captions", CAPTION_STYLES, "pop"), cap_y=f.number("cap_y", None, 0, 1920, integer=True),
        face=_face(f), game_cx=f.number("game_cx", 0.5, 0, 1), zoom=f.number("zoom", 1.0, 1, 3),
        game_eq=f.text("game_eq", None), enhance=f.choice("enhance", (None, "clean"), None),
        seam=f.number("seam", 1010, 400, 1500, integer=True), letter_y=f.number("letter_y", 650, 0, 1900, integer=True),
        letter_h=f.number("letter_h", 940, 200, 1920, integer=True), pip=_pip(f),
        fps=f.choice("fps", (None, 30, 60), None), logo=_logo(f), beats=_beats(f), fx=_fx(f),
        sfx=f.choice("sfx", tuple(PACKS), "none"), notes=_notes(f), ask=_ask(f), cta=cta,
        cta_secs=f.number("cta_secs", 2.5, 0.5, 6), cards=_cards(f), fixes=_fixes(f), ad=f.flag("ad", False),
        ad_y=f.number("ad_y", None, 0, 1900, integer=True), channel=_channel(f),
        voice_focus=f.flag("voice_focus", True), game_bed=f.number("game_bed", 0.4, 0, 1),
        ignored=sorted(set(data) - KNOWN_KEYS))
