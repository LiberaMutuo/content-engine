"""Profili: one JSON per client or channel, profiles/<nome>.json (format in docs/adr/0006). A Ricetta names its
Profilo; the Profilo gives the look (accent and highlight colours, font), the logo, the channel of the card hook,
the CTA, the language, the hashtags, whether the campaign is paid (the AD line) and the durations the Cancello
accepts. Loaded and checked here, with errors in plain Italian that name the Profilo."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.errors import ProfileError, RecipeError
from content_engine.fields import Fields
from content_engine.ids import is_valid_id
from content_engine.overlays import LIME, RED, Brand, has_font

ENGINE_PROFILES = Path(__file__).resolve().parents[1] / "profiles"     # the engine's own: the made-up example
KEYS = ("name", "language", "colors", "font", "logo", "channel", "cta", "hashtags", "paid", "min_secs", "max_secs")
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
MIN_CONTRAST = 3.0          # the accent word on the white hook box (WCAG, large type)
HASHTAG = re.compile(r"^#[^\s#]+$")


@dataclass
class Profile:
    name: str                   # the file's name: what a Ricetta writes in "profile"
    path: Path
    title: str = ""             # who it is ("name" in the JSON)
    brand: Brand = Brand()
    language: str | None = None
    logo: dict | None = None
    channel: dict | None = None
    cta: str | None = None
    hashtags: list = field(default_factory=list)
    paid: bool = False
    min_secs: float | None = None
    max_secs: float | None = None


def _rgb(text):
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def contrast_on_white(rgb):
    """WCAG contrast ratio between the colour and white."""
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    lum = 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])
    return 1.05 / (lum + 0.05)


def _colors(f):
    v = f.value("colors", {})
    usage = "Serve {\"accent\": \"#E62832\", \"highlight\": \"#C8FF2E\"} (colori esadecimali #RRGGBB)."
    if not isinstance(v, dict) or set(v) - {"accent", "highlight"} or \
            not all(isinstance(c, str) and COLOR.match(c) for c in v.values()):
        f.fail("colors", usage)
    accent = _rgb(v["accent"]) if "accent" in v else RED
    if contrast_on_white(accent) < MIN_CONTRAST:
        raise ProfileError(f"\"colors\"{f.where}: l'accento {v['accent']} è troppo chiaro sul riquadro bianco "
                           f"dell'hook (contrasto {contrast_on_white(accent):.1f}, serve almeno {MIN_CONTRAST:g}): "
                           "scegli un colore più scuro")
    return accent, _rgb(v["highlight"]) if "highlight" in v else LIME


def _font(f):
    family = f.text("font", "Inter")
    if not family.strip() or not has_font(family):
        raise ProfileError(f"\"font\"{f.where}: font {family!r} non trovato. Usa un font installato (fc-list) o uno "
                           "di assets/fonts con la sua licenza, per esempio Inter o Anton")
    return family


def _hashtags(f):
    v = f.value("hashtags", [])
    if not isinstance(v, list) or not all(isinstance(h, str) and (HASHTAG.match(h) or h.startswith("@")) for h in v):
        f.fail("hashtags", "Serve un elenco di hashtag senza spazi, per esempio [\"#padova\", \"#pasticceria\"] "
                           "(o un @account).")
    return list(v)


def _language(f):
    language = f.text("language", None)
    if language is not None:
        from content_engine.transcript import check_language
        try:
            check_language(language)
        except RecipeError as e:
            raise ProfileError(f"\"language\"{f.where}: {e}")
    return language


def read_profile(path):
    """The Profilo in `path`, checked."""
    path = Path(path)
    name = path.stem
    where = f" nel profilo {name}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ProfileError(f"profilo {name} non trovato: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ProfileError(f"il profilo {name} ({path}) non è un JSON valido: {e}")
    if not isinstance(data, dict):
        raise ProfileError(f"il profilo {name} ({path}) deve essere un oggetto JSON {{...}}")
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise ProfileError(f"campo sconosciuto \"{unknown[0]}\"{where}: i campi sono {', '.join(KEYS)} "
                           "(docs/adr/0006)")
    f = Fields(data, path.parent.resolve(), ProfileError, where)
    accent, highlight = _colors(f)
    min_secs, max_secs = f.number("min_secs", None, 1, 600), f.number("max_secs", None, 1, 600)
    if min_secs is not None and max_secs is not None and min_secs > max_secs:
        raise ProfileError(f"\"min_secs\"{where} ({min_secs:g}) è più grande di \"max_secs\" ({max_secs:g})")
    return Profile(name=name, path=path.resolve(), title=f.text("name", ""),
                   brand=Brand(accent=accent, highlight=highlight, font=_font(f)), language=_language(f),
                   logo=f.logo(), channel=f.channel() if "channel" in data else None, cta=f.text("cta", None),
                   hashtags=_hashtags(f), paid=f.flag("paid", False), min_secs=min_secs, max_secs=max_secs)


def profile_folders(start):
    """Where Profili are looked for: a profiles/ folder in `start` or in any folder above it, then the engine's."""
    start = Path(start).resolve()
    found = [d / "profiles" for d in (start, *start.parents) if (d / "profiles").is_dir()]
    return found + ([ENGINE_PROFILES] if ENGINE_PROFILES not in found else [])


def find_profile(ref, start):
    """The Profilo a Ricetta names: a name (profiles/<name>.json, looked for from `start` upwards) or a .json
    path relative to `start`."""
    if not isinstance(ref, str) or not ref.strip():
        raise ProfileError(f"\"profile\" non valido: {ref!r}. Serve il nome di un profilo (profiles/<nome>.json)")
    if ref.endswith(".json"):
        return read_profile((Path(start) / ref).resolve())
    if not is_valid_id(ref):
        raise ProfileError(f"\"profile\" non valido: {ref!r}. Serve il nome di un profilo (solo lettere, numeri, _ "
                           "e -) o il percorso di un file .json")
    folders = profile_folders(start)
    for folder in folders:
        if (folder / f"{ref}.json").is_file():
            return read_profile(folder / f"{ref}.json")
    names = sorted({p.stem for folder in folders for p in folder.glob("*.json")})
    raise ProfileError(f"profilo {ref} non trovato: cercato {ref}.json in {', '.join(str(d) for d in folders)}. "
                       f"Profili che ci sono: {', '.join(names) or 'nessuno'}")
