"""Profili: one JSON per client or channel, profiles/<nome>.json (format in docs/adr/0006). A Ricetta names its
Profilo; the Profilo gives the look (accent and highlight colours, font), the logo, the channel of the card hook,
the CTA, the language, the hashtags, whether the campaign is paid (the AD line) and the durations the Cancello
accepts. Loaded and checked here, with errors in plain Italian that name the Profilo."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.errors import ProfileError
from content_engine.fields import Fields
from content_engine.ids import is_valid_id
from content_engine.overlays import BOX, LIME, RED, Brand, font_family, is_variable
from content_engine.voice import VOICES

ENGINE_PROFILES = Path(__file__).resolve().parents[1] / "profiles"     # the engine's own: the made-up example
KEYS = ("name", "language", "colors", "font", "logo", "channel", "cta", "hashtags", "paid", "min_secs", "max_secs",
        "slots", "voice")
SLOTS = ("17:30", "20:00", "01:00")     # when to post, Italian time: the Studio's, for a US TikTok audience
SLOT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
MIN_CONTRAST = 3.0          # the accent word on the white hook box, black type on the box (WCAG, large type)
WIDEST = (7.0, 60.0)        # the durations of any Clip (Studio, Content Rewards), when a bound is left out
HASHTAG = re.compile(r"^(#[^\s#@]+|@[^\s#@]+|[^\s#@]+\.[^\s#@]+)$")    # #tag, @account, link (twitch.tv/x)
MIN_HIGHLIGHT = 0.12        # luminance: darker highlights vanish into the subtitles' black outline
SEARCH_UP = 3               # profiles/ folders looked for in the Ricetta's folder and this many above it


@dataclass
class Profile:
    id: str                     # the file's name: what a Ricetta writes in "profile"
    path: Path
    name: str = ""              # who it is
    brand: Brand = Brand()
    language: str | None = None
    logo: dict | None = None
    channel: dict | None = None
    cta: str | None = None
    hashtags: list = field(default_factory=list)
    paid: bool = False
    min_secs: float | None = None
    max_secs: float | None = None
    slots: tuple = SLOTS        # the times to post the Clips of one Consegna, in order
    voice: str | None = None    # "clean": the clean voice for every Clip (docs/adr/0010); a Ricetta may say otherwise

    @property
    def default_slots(self):
        """True when the Profilo leaves the times to the Studio's (a US TikTok audience)."""
        return tuple(self.slots) == SLOTS


def _rgb(text):
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def contrast(a, b):
    """WCAG contrast ratio between two colours."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _colors(f):
    """accent (on the white hook box), highlight (white subtitles with a black outline), box (black type on it)."""
    v = f.value("colors", {})
    usage = ("Serve {\"accent\": \"#E62832\", \"highlight\": \"#C8FF2E\", \"box\": \"#FFD400\"} (colori "
             "esadecimali #RRGGBB, tutti facoltativi).")
    if not isinstance(v, dict) or set(v) - {"accent", "highlight", "box"} or \
            not all(isinstance(c, str) and COLOR.match(c) for c in v.values()):
        f.fail("colors", usage)
    accent, highlight, box = (_rgb(v[k]) if k in v else d for k, d in
                              (("accent", RED), ("highlight", LIME), ("box", BOX)))
    problems = []
    if contrast(accent, (255, 255, 255)) < MIN_CONTRAST:
        problems.append(f"l'accento {v['accent']} è troppo chiaro sul riquadro bianco dell'hook (contrasto "
                        f"{contrast(accent, (255, 255, 255)):.1f}, serve almeno {MIN_CONTRAST:g}): scegli un colore "
                        "più scuro")
    if min(highlight) > 180 or _luminance(highlight) < MIN_HIGHLIGHT:
        problems.append(f"l'evidenza {v['highlight']} si confonde con il bianco dei sottotitoli o con il loro bordo "
                        "nero: scegli un colore acceso")
    if contrast(box, (0, 0, 0)) < MIN_CONTRAST:
        problems.append(f"il riquadro {v['box']} è troppo scuro per la scritta nera della domanda e della CTA: "
                        "scegli un colore più chiaro")
    if problems:
        raise ProfileError(f"\"colors\"{f.where}: " + "; ".join(problems))
    return accent, highlight, box


def _font(f):
    name = f.text("font", "Inter")
    family = font_family(name) if name.strip() else None
    if family is None:
        raise ProfileError(f"\"font\"{f.where}: font {name!r} non trovato. Scrivi il nome della famiglia di un "
                           "font installato (fc-list) o di uno in assets/fonts con la sua licenza, per esempio Inter o "
                           "Anton")
    if is_variable(family):
        raise ProfileError(f"\"font\"{f.where}: {family} è un font variabile (un file per tutti i pesi) e uscirebbe "
                           "sottilissimo: metti in assets/fonts i file statici del peso Black o Bold, con la licenza")
    return family


def _hashtags(f):
    v = f.value("hashtags", [])
    if not isinstance(v, list) or not all(isinstance(h, str) and HASHTAG.match(h) for h in v):
        f.fail("hashtags", "Serve un elenco senza spazi di hashtag, account o link, per esempio [\"#padova\", "
                           "\"@forno.esempio\", \"twitch.tv/canale\"].")
    if any(h.lower() == "#ad" for h in v):
        raise ProfileError(f"\"hashtags\"{f.where}: togli \"#ad\": la Consegna lo aggiunge da sola, solo se la "
                           "campagna è a pagamento (\"paid\": true)")
    return list(v)


def _slots(f):
    v = f.value("slots", list(SLOTS))
    if not isinstance(v, list) or not v or not all(isinstance(t, str) and SLOT.match(t) for t in v):
        f.fail("slots", "Serve un elenco di orari in ora italiana, per esempio [\"12:30\", \"18:30\", \"21:00\"].")
    return tuple(v)


def read_profile(path):
    """The Profilo in `path`, checked."""
    path = Path(path)
    profile_id = path.stem
    where = f" nel profilo {profile_id}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ProfileError(f"profilo {profile_id} non trovato: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ProfileError(f"il profilo {profile_id} ({path}) non è un JSON valido: {e}")
    if not isinstance(data, dict):
        raise ProfileError(f"il profilo {profile_id} ({path}) deve essere un oggetto JSON {{...}}")
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise ProfileError(f"campo sconosciuto \"{unknown[0]}\"{where}: i campi sono {', '.join(KEYS)} "
                           "(docs/adr/0006)")
    f = Fields(data, path.parent.resolve(), ProfileError, where)
    accent, highlight, box = _colors(f)
    min_secs, max_secs = f.number("min_secs", None, 1, 600), f.number("max_secs", None, 1, 600)
    low, high = min_secs or WIDEST[0], max_secs or WIDEST[1]      # a bound left out is the widest one
    if low > high:
        raise ProfileError(f"durate \"min_secs\" e \"max_secs\"{where}: la minima ({low:g} s) è più grande della "
                           f"massima ({high:g} s; quella che manca vale {WIDEST[0]:g} o {WIDEST[1]:g} s)")
    return Profile(id=profile_id, path=path.resolve(), name=f.text("name", ""),
                   brand=Brand(accent=accent, highlight=highlight, box=box, font=_font(f)), language=f.language(),
                   logo=f.logo(), channel=f.channel() if "channel" in data else None, cta=f.text("cta", None),
                   hashtags=_hashtags(f), paid=f.flag("paid", False), min_secs=min_secs, max_secs=max_secs,
                   slots=_slots(f), voice=f.choice("voice", (None,) + VOICES, None))


def profile_folders(start):
    """Where Profili are looked for: a profiles/ folder in `start` or up to SEARCH_UP folders above it (a Ricetta in
    work/<id>/ finds the project's), then the engine's."""
    start = Path(start).resolve()
    found = [d / "profiles" for d in (start, *start.parents)[:SEARCH_UP + 1] if (d / "profiles").is_dir()]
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
