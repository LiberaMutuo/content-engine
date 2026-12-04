"""The Ricetta: one JSON file describing one Clip (format in docs/adr/0005). Loaded and checked here, with
errors in plain Italian."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.captions import CAPTION_STYLES
from content_engine.errors import RecipeError
from content_engine.cover import GRID_H, GRID_TOP
from content_engine.fields import Fields, is_number, italian_number
from content_engine.ids import is_valid_id
from content_engine.overlays import Brand
from content_engine.profiles import Profile, find_profile
from content_engine.sfx import PACKS
from content_engine.timeline import Timeline
from content_engine.voice import VOICES

RIGHTS = ("campagna", "cliente", "proprio")
TALK_LAYOUTS = ("center", "auto", "stack")
GAME_LAYOUTS = ("split", "facefirst", "letter", "full")
SCREEN_LAYOUTS = ("screen",)           # a screen recording in a panel, zooms on the points the Ricetta gives
PANEL_LAYOUTS = GAME_LAYOUTS + SCREEN_LAYOUTS     # the Cancello watches only their panel
SCREEN_Y, SCREEN_H = 600, 608          # the screen panel: 1080 wide, 16:9
GAME_EQ = r"eq=[a-z0-9_.:=-]+"         # the only filter a Ricetta may add to the game panel
LAYOUTS = TALK_LAYOUTS + GAME_LAYOUTS + SCREEN_LAYOUTS
HOOK_STYLES = ("box", "card", "kinetic")
FX = ("punch", "shake", "flash", "drift")
KNOWN_KEYS = {"id", "source", "rights", "segments", "hook", "language", "transcript", "reframe", "layout",
              "hook_style", "hook_upper", "hook_y", "captions", "cap_y", "face", "game_cx", "zoom", "game_eq",
              "enhance", "seam", "letter_y", "letter_h", "pip", "fps", "logo", "beats", "fx", "sfx", "notes", "ask",
              "cta", "cta_secs", "cards", "fixes", "ad", "ad_y", "channel", "voice_focus", "game_bed", "voice",
              "cover", "zooms", "profile"}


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
    hook_upper: bool | None = None   # None: upper case, except the card hook (a sentence, as in the Studio)
    hook_y: int | None = None
    captions: str = "pop"
    cap_y: int | None = None
    face: list | None = None     # webcam box, fractions of the frame; None: found by YuNet
    game_cx: float = 0.5
    zoom: float = 1.0
    game_eq: str | None = None
    enhance: str | None = None
    seam: int | None = None          # split: 1010, facefirst: 820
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
    cta_secs: float = 3.0
    cards: list = field(default_factory=list)
    fixes: dict = field(default_factory=dict)
    ad: bool = False
    ad_y: int | None = None
    channel: dict = field(default_factory=lambda: {"name": "", "handle": ""})
    voice_focus: bool = True
    game_bed: float = 0.4
    voice: str = "focus"
    cover: dict | None = None       # {"at": second of the Clip, "title", "y"}: the reel's cover (content_engine.cover)
    zooms: list = field(default_factory=list)   # screen: [{"at": second of the Clip, "box": [x, y, w, h] or None}]
    profile: Profile | None = None
    ignored: list = field(default_factory=list)     # keys the engine does not use (yet)

    @property
    def brand(self):
        return self.profile.brand if self.profile else Brand()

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

    @property
    def upper(self):
        return self.hook_upper if self.hook_upper is not None else self.hook_style != "card"

    @property
    def needs_webcam(self):
        return self.layout in ("split", "facefirst", "full") or (self.layout in ("letter", "screen")
                                                                 and self.pip is not None)


def rights_problem(rights):
    """The message for a missing or wrong base dei diritti."""
    if rights in (None, ""):
        return ("manca la base dei diritti: indica campagna, cliente o proprio "
                "(\"rights\" nella ricetta, --diritti nella shortlist). Senza diritti il motore non lavora.")
    return f"base dei diritti non valida: {rights!r}. Valori ammessi: {', '.join(RIGHTS)}."


def _check_segment(seg):
    ok = (isinstance(seg, (list, tuple)) and len(seg) in (2, 3)
          and all(is_number(t) for t in seg[:2]) and 0 <= seg[0] < seg[1])
    if not ok:
        raise RecipeError(f"segmento non valido: {seg!r} (serve [inizio, fine] in secondi, con inizio < fine, "
                          "oppure [inizio, fine, velocità])")
    return [float(seg[0]), float(seg[1])] + list(seg[2:])


def _face(f):
    v = f.data.get("face")
    if v is None:
        return None
    ok = (isinstance(v, list) and len(v) == 4 and all(is_number(x) for x in v) and v[0] >= 0 and v[1] >= 0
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


def _zooms(f):
    def box_ok(b):
        return b is None or (isinstance(b, list) and len(b) == 4 and all(is_number(x) for x in b) and b[0] >= 0
                             and b[1] >= 0 and b[2] > 0 and b[3] > 0 and b[0] + b[2] <= 1.001
                             and b[1] + b[3] <= 1.001)

    def ok(z):
        return is_number(z["at"]) and z["at"] >= 0 and box_ok(z["box"])
    zooms = _timed(f, "zooms", f.value("zooms", []), ("at", "box"), ok)
    return sorted(({"at": float(z["at"]), "box": None if z["box"] is None else [float(x) for x in z["box"]]}
                   for z in zooms), key=lambda z: z["at"])


def _notes(f):
    def ok(n):
        return (is_number(n["from"]) and is_number(n["to"]) and 0 <= n["from"] < n["to"]
                and isinstance(n["text"], str) and n["text"].strip() and is_number(n.get("y", 0)))
    return _timed(f, "notes", f.value("notes", []), ("from", "to", "text"), ok)


def _cards(f):
    def ok(c):
        return (is_number(c["at"]) and c["at"] >= 0 and is_number(c.get("dur", 1.0)) and c.get("dur", 1.0) >= 0.3
                and isinstance(c["text"], str) and c["text"].strip() and isinstance(c.get("sub", ""), str)
                and is_number(c.get("y", 1350)) and 0 <= c.get("y", 1350) <= 1920)
    cards = _timed(f, "cards", f.value("cards", []), ("at", "text"), ok)
    for c in cards:
        c.setdefault("dur", 1.0)
    return cards


COVER_KEYS = {"at", "title", "y"}
COVER_END = 0.1                 # the cover's frame comes at least this long before the Clip ends


def _cover(f, duration):
    v = f.data.get("cover")
    if v is None:
        return None
    extra = sorted(set(v) - COVER_KEYS) if isinstance(v, dict) else []
    if not isinstance(v, dict) or extra:
        more = f" (campi in più: {', '.join(extra)})" if extra else ""
        f.fail("cover", f"Serve {{\"at\": secondo della clip, \"title\": \"IL TITOLO\"}} e, se vuoi, \"y\" (il "
                        f"centro del titolo){more}.")
    last = duration - COVER_END
    if not is_number(v.get("at")) or not 0 <= v["at"] <= last:
        f.fail("cover", f"\"at\" è il secondo della clip da cui prendere il fotogramma: da 0 a "
                        f"{italian_number(round(last, 2))}.")
    if not isinstance(v.get("title"), str) or not v["title"].strip():
        f.fail("cover", "Manca \"title\": il titolo della copertina.")
    y = v.get("y")
    if y is not None and (not is_number(y) or not GRID_TOP < y < GRID_TOP + GRID_H):
        f.fail("cover", f"\"y\" è il centro del titolo, dentro la parte che la griglia mostra: da {GRID_TOP + 1} a "
                        f"{GRID_TOP + GRID_H - 1}.")
    return {"at": float(v["at"]), "title": v["title"], "y": None if y is None else int(y)}


def _ask(f):
    v = f.data.get("ask")
    if v is None:
        return None
    if not isinstance(v, dict) or not isinstance(v.get("text"), str) or not v["text"].strip() \
            or not is_number(v.get("secs", 1.6)) or not 0.5 <= v.get("secs", 1.6) <= 5:
        f.fail("ask", "Serve {\"text\": \"LA DOMANDA?\", \"secs\": 1.6} (secs da 0,5 a 5).")
    return {"text": v["text"], "secs": float(v.get("secs", 1.6))}


def _beats(f):
    v = f.value("beats", {})
    if not isinstance(v, dict):
        f.fail("beats", "Serve {\"punch\": [[inizio, fine]], \"payoff\": [secondo]}.")
    punch, payoff = v.get("punch", []), v.get("payoff", [])
    ok = (isinstance(punch, list) and isinstance(payoff, list)
          and all(isinstance(p, list) and len(p) == 2 and all(is_number(x) for x in p) and 0 <= p[0] < p[1]
                  for p in punch)
          and all(is_number(p) and p >= 0 for p in payoff))
    if not ok:
        f.fail("beats", "Serve {\"punch\": [[inizio, fine]], \"payoff\": [secondo]} in secondi del sorgente.")
    return {"punch": [[float(a), float(b)] for a, b in punch], "payoff": [float(p) for p in payoff]}


def _fx(f):
    v = f.value("fx", [])
    if not isinstance(v, list) or any(x not in FX for x in v):
        f.fail("fx", f"Serve un elenco con {', '.join(FX)}.")
    return list(v)


def _pip(f):
    v = f.data.get("pip")
    if v is None:
        return None
    if not isinstance(v, dict) or not all(is_number(v.get(k, 0)) and 0 <= v.get(k, 0) <= 1900 for k in ("x", "y")) \
            or not (is_number(v.get("size", 330)) and 60 <= v.get("size", 330) <= 1080):
        f.fail("pip", "Serve {\"size\": 330, \"x\": 36, \"y\": 674} in pixel (size da 60 a 1080).")
    return {k: int(v[k]) for k in ("size", "x", "y") if k in v}


def _fixes(f):
    v = f.value("fixes", {})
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


def load_recipe(path, defaults=None):
    """The Ricetta in `path`, checked. `defaults` fill the fields it leaves out (remake gives source, rights,
    profile and language)."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RecipeError(f"ricetta non trovata: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RecipeError(f"la ricetta {path.name} non è un JSON valido: {e}")
    if not isinstance(data, dict):
        raise RecipeError(f"la ricetta {path.name} deve essere un oggetto JSON {{...}}")
    data = {**(defaults or {}), **data}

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
    duration = Timeline(segments).duration              # checks the speeds
    base_dir = path.parent.resolve()
    f = Fields(data, base_dir)
    profile = find_profile(data["profile"], base_dir) if "profile" in data else None
    transcript = f.text("transcript", None)
    # the Ricetta wins over its Profilo (a field it writes, even empty or null, is its own), except for the AD line:
    # only the Profilo knows whether the campaign is paid

    def own(key, read, from_profile, default):
        if profile is not None and key in data and data[key] is None:
            return default                                  # null: none, not the Profilo's
        return read() if key in data or profile is None else (from_profile if from_profile is not None else default)
    language = own("language", f.language, profile and profile.language, None)
    cta = own("cta", lambda: f.text("cta", ""), profile and profile.cta, "")
    logo = own("logo", f.logo, profile and profile.logo, None)
    channel = own("channel", f.channel, profile and profile.channel, {"name": "", "handle": ""})
    voice = own("voice", lambda: f.choice("voice", VOICES, "focus"), profile and profile.voice, "focus")
    unused = [k for k in ("voice_focus", "game_bed") if k in data and voice == "clean"]   # only the clean voice is heard
    ad = f.flag("ad", None)
    if profile is not None:
        if ad is not None and ad != profile.paid:
            paid = "sì" if profile.paid else "no"
            raise RecipeError(f"\"ad\": {json.dumps(ad)} contraddice il profilo {profile.id} (campagna a pagamento: "
                              f"{paid}). Togli \"ad\" dalla ricetta: lo decide il profilo")
        ad = profile.paid
    ad = bool(ad)
    layout = _layout(f)
    zooms = _zooms(f)
    if zooms and layout != "screen":
        unused.append("zooms")                      # only the screen layout zooms
    panel_y, panel_h = (SCREEN_Y, SCREEN_H) if layout == "screen" else (650, 940)
    letter_y, letter_h = f.number("letter_y", panel_y, 0, 1900, integer=True), \
        f.number("letter_h", panel_h, 200, 1920, integer=True)
    if layout in ("letter", "screen") and letter_y + letter_h > 1920:
        raise RecipeError(f"\"letter_y\" + \"letter_h\" = {letter_y + letter_h}: il pannello del gioco esce dal "
                          "fotogramma (alto 1920)")
    game_eq = f.text("game_eq", None)
    if game_eq is not None and not re.fullmatch(GAME_EQ, game_eq):
        f.fail("game_eq", "Serve un filtro eq di ffmpeg, per esempio \"eq=brightness=0.05:gamma=1.25:saturation=1.1\".")
    return Recipe(
        id=clip_id, source=str(data["source"]), base_dir=base_dir, rights=rights, segments=segments,
        hook=f.text("hook", ""), language=language,
        transcript=(path.parent / transcript).resolve() if transcript else None, layout=layout,
        hook_style=f.choice("hook_style", HOOK_STYLES, "box"), hook_upper=f.flag("hook_upper", None),
        hook_y=f.number("hook_y", None, 0, 1920, integer=True),
        captions=f.choice("captions", CAPTION_STYLES, "pop"), cap_y=f.number("cap_y", None, 0, 1920, integer=True),
        face=_face(f), game_cx=f.number("game_cx", 0.5, 0, 1), zoom=f.number("zoom", 1.0, 1, 3),
        game_eq=game_eq, enhance=f.choice("enhance", (None, "clean"), None),
        seam=f.number("seam", None, 400, 1500, integer=True), letter_y=letter_y, letter_h=letter_h, pip=_pip(f),
        fps=f.choice("fps", (None, 30, 60), None), logo=logo, beats=_beats(f), fx=_fx(f),
        sfx=f.choice("sfx", tuple(PACKS), "none"), notes=_notes(f), ask=_ask(f), cta=cta,
        cta_secs=f.number("cta_secs", 3.0, 0.5, 6), cards=_cards(f), fixes=_fixes(f), ad=ad,
        ad_y=f.number("ad_y", None, 0, 1900, integer=True), channel=channel,
        voice_focus=f.flag("voice_focus", True), game_bed=f.number("game_bed", 0.4, 0, 1), voice=voice,
        cover=_cover(f, duration), zooms=zooms if layout == "screen" else [], profile=profile,
        ignored=sorted(set(data) - KNOWN_KEYS) + unused)
