"""The Script of a reel (docs/adr/0008): the text Bogdan says, read from its JSON with clear messages, and its
teleprompter text. The checks on it are in content_engine.copygate."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from content_engine.errors import ScriptError
from content_engine.ids import is_valid_id

FORMATS = ("parlato", "movimento", "schermo", "dietro-le-quinte")
KEYS = {"id", "profile", "format", "target_secs", "idea", "hooks", "beats", "cta", "claims", "caption", "comment"}
MIN_SECS, MAX_SECS = 5, 180
QUESTION_CHARS = 8          # a first comment shorter than this is no real question
PROMPTER_WORDS = 7          # words on one teleprompter line


@dataclass
class Beat:
    text: str
    improvise: bool = False     # the text is a trace: Bogdan says it a braccio


@dataclass
class Claim:
    text: str                   # a number or a fact said in the reel
    source: str                 # where it comes from


@dataclass
class Script:
    id: str
    format: str
    target_secs: float
    idea: str
    hooks: list                 # str
    beats: list                 # Beat
    cta: str
    claims: list                # Claim
    caption: str
    comment: str
    profile: str = ""


def is_question(text):
    """A first comment: a real question, not "like e segui"."""
    text = text.strip()
    return text.endswith("?") and len(text) >= QUESTION_CHARS


def _filled(value):
    return isinstance(value, str) and bool(value.strip())


def _field(data, key, where, valid, what):
    value = data.get(key)
    if not valid(value):
        raise ScriptError(f"{where}: \"{key}\": {what}")
    return value


def load_script(path):
    """A Script, checked: every field there and of the right kind, with a message that says what to write."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ScriptError(f"lo script {path} non c'è: controlla il percorso")
    except OSError as e:
        raise ScriptError(f"lo script {path} non si legge ({e}): serve un file .json")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ScriptError(f"{path} non è un JSON valido ({e}): correggilo e rilancia")
    where = path.name
    if not isinstance(data, dict):
        raise ScriptError(f"{where}: uno script è un oggetto JSON con {', '.join(sorted(KEYS))}")
    extra = sorted(set(data) - KEYS)
    if extra:
        raise ScriptError(f"{where}: campi non previsti: {', '.join(extra)} (ammessi: {', '.join(sorted(KEYS))})")
    sid = _field(data, "id", where, lambda v: isinstance(v, str) and is_valid_id(v),
                 "solo lettere, numeri, _ e -, senza spazi")
    fmt = _field(data, "format", where, lambda v: v in FORMATS, f"uno tra {', '.join(FORMATS)}")
    secs = _field(data, "target_secs", where,
                  lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and MIN_SECS <= v <= MAX_SECS,
                  f"i secondi del reel, un numero tra {MIN_SECS} e {MAX_SECS}")
    idea = _field(data, "idea", where, _filled, "l'idea del reel, in una frase")
    hooks = _field(data, "hooks", where, lambda v: isinstance(v, list) and v and all(_filled(h) for h in v),
                   "le versioni dell'hook, ognuna un testo")
    raw = _field(data, "beats", where, lambda v: isinstance(v, list) and v,
                 "i punti del reel: [{\"text\": \"...\", \"improvise\": true|false}]")
    beats = []
    for n, b in enumerate(raw, 1):
        if not isinstance(b, dict) or set(b) - {"text", "improvise"} or not _filled(b.get("text")) \
                or not isinstance(b.get("improvise", False), bool):
            raise ScriptError(f"{where}: \"beats\", punto {n}: ogni battuta è "
                              "{\"text\": \"...\", \"improvise\": true|false}")
        beats.append(Beat(b["text"].strip(), b.get("improvise", False)))
    cta = _field(data, "cta", where, lambda v: isinstance(v, str), "la chiamata all'azione, un testo (anche vuoto)")
    raw = _field(data, "claims", where, lambda v: isinstance(v, list),
                 "le affermazioni con la fonte: [{\"text\": \"...\", \"source\": \"...\"}]")
    claims = []
    for n, c in enumerate(raw, 1):
        if not isinstance(c, dict) or set(c) != {"text", "source"} or not _filled(c["text"]) \
                or not _filled(c["source"]):
            raise ScriptError(f"{where}: \"claims\", affermazione {n}: servono \"text\" e \"source\" "
                              "(da dove viene il numero o il fatto)")
        claims.append(Claim(c["text"].strip(), c["source"].strip()))
    caption = _field(data, "caption", where, _filled, "il testo del post")
    comment = _field(data, "comment", where, lambda v: isinstance(v, str) and is_question(v),
                     "la domanda del primo commento, vera e specifica, finisce con ?")
    profile = data.get("profile", "")
    if not isinstance(profile, str):
        raise ScriptError(f"{where}: \"profile\": il nome del Profilo, un testo")
    return Script(id=sid, format=fmt, target_secs=secs, idea=idea.strip(), hooks=[h.strip() for h in hooks],
                  beats=beats, cta=cta.strip(), claims=claims, caption=caption.strip(), comment=comment.strip(),
                  profile=profile)


def prompter_lines(text):
    """A text in teleprompter lines: a new line where the voice stops (a comma or a full stop followed by a space,
    so 3.000 and 17:30 stay whole), and long pieces in lines of even length, PROMPTER_WORDS words at most."""
    out = []
    for piece in re.split(r"(?<=[,;:.!?])\s+", text.strip()):
        words = piece.split()
        if not words:
            continue
        parts = -(-len(words) // PROMPTER_WORDS)
        size = -(-len(words) // parts)
        out += [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    return out


def teleprompter(script, hook=1):
    """The text Bogdan reads while he records: the hook he chose, the beats (the ones to say a braccio marked),
    the call to action; short lines, an empty line between beats."""
    if not 1 <= hook <= len(script.hooks):
        raise ScriptError(f"hook: scegli un numero da 1 a {len(script.hooks)}")
    lines = prompter_lines(script.hooks[hook - 1]) + [""]
    for beat in script.beats:
        beat_lines = prompter_lines(beat.text)
        if beat.improvise and beat_lines:
            beat_lines[0] = f"[A BRACCIO] {beat_lines[0]}"
        lines += beat_lines + [""]
    lines += prompter_lines(script.cta)
    return "\n".join(lines).rstrip() + "\n"
