"""Cancello del copy (docs/adr/0008): deterministic checks on every text Bogdan posts or says, before it reaches
him. Claude writes; this only says whether the text sounds like AI, promises money, asks for two things at once,
hides the hook or does not fit the length. Also the Script of a reel and its teleprompter text."""
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.errors import ScriptError
from content_engine.ids import is_valid_id

AI_PHRASES = Path(__file__).resolve().parents[1] / "assets" / "copy" / "frasi_ai.txt"
FORMATS = ("parlato", "movimento", "schermo", "dietro-le-quinte")
WPS = 2.5                   # words a second read aloud, until the Profilo di voce says Bogdan's own
LENGTH_SLACK = 0.20         # a text may be this much longer or shorter than its length
FIRST_LINE = 125            # characters IG shows of a caption before "altro": the hook has to be in there
HOOK_WORDS = 12             # an hook said in 3–4 seconds
HOOKS = 3
MAX_BEATS = 6               # more points than this in one reel are more than one idea
IDEA_WORDS = 25
MAX_DASHES = 2
MAX_EMOJI = 3
PROMPTER_WORDS = 7          # words on one teleprompter line
SCRIPT_KEYS = {"id", "profile", "format", "target_secs", "idea", "hooks", "beats", "cta", "claims", "caption",
               "comment"}

CONTRASTS = [
    re.compile(r"\bnon è (?:solo |soltanto |più )?[^.!?\n]{1,60}?[,;:—]\s*(?:ma )?è\b"),
    re.compile(r"\bit'?s not (?:just |only )?[^.!?\n]{1,60}?[,;:—]\s*(?:but )?it'?s\b"),
    re.compile(r"\bnot (?:just|only) [^.!?\n]{1,40}?,\s*but\b"),
]
_MONEY = r"(?:€|euro|eur|\$|dollari|dollars?)"
_AMOUNT = r"\d[\d.,]*\s*k?"
PROMISES = [
    re.compile(rf"(?:{_MONEY}\s*{_AMOUNT}|{_AMOUNT}\s*{_MONEY})\s*(?:al|a|per|ogni|/)?\s*"
               r"(?:mese|settimana|giorno|month|week|day|mo)\b"),
    re.compile(r"\bgarantit[oaie]\b|\bguaranteed\b"),
    re.compile(r"\breddito passivo\b|\bpassive income\b|\bguadagn\w* passiv\w*"),
    re.compile(r"\bsoldi facili\b|\bguadagn\w* facil\w*|\bfacile guadagnare\b|\beasy money\b|\bget rich\b"
               r"|\bdiventa(?:re)? ricc\w*"),
    re.compile(r"\bsenza (?:fare niente|sforzo)\b|\bwithout (?:doing anything|any effort)\b"),
]
CTAS = {
    "link in bio": r"\blink in bio\b",
    "segui": r"\bsegui(?:mi|ci)?\b|\bfollow\b",
    "commenta": r"\bcommenta\b|\bscrivi(?:mi)?\b[^.!?\n]{0,20}\bcomment\w*|\bscrivimi\b|\bcomment\b",
    "salva": r"\bsalva(?:lo|la|telo)?\b|\bsave (?:this|it)\b",
    "condividi": r"\bcondividi(?:lo|la)?\b|\bshare (?:this|it|with)\b",
    "iscriviti": r"\biscriviti\b|\bsubscribe\b",
    "clicca": r"\bclicca\b|\bclick\b",
    "tagga": r"\btagga\b|\btag (?:a|someone)\b",
    "messaggio": r"\bdm\b|\bmandami un messaggio\b|\bscrivimi in privato\b",
}
EXAMPLES = re.compile(r"\bper esempio\b|\bad esempio\b|\bfor example\b|\bfor instance\b")


@dataclass
class CopyResult:
    reasons: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.reasons


@dataclass
class Beat:
    text: str
    improvise: bool = False


@dataclass
class Script:
    path: Path
    id: str
    format: str
    target_secs: float
    idea: str
    hooks: list
    beats: list             # Beat
    cta: str
    claims: list            # [{"text", "source"}]
    caption: str
    comment: str
    profile: str = ""


def read_phrases():
    """The AI phrases of assets/copy/frasi_ai.txt, one per line, comments left out."""
    lines = AI_PHRASES.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def _plain(text):
    return unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'").lower()


def _words(text):
    return re.findall(r"\w+", text)


def _found(pattern, text):
    m = pattern.search(text)
    return m.group(0).strip() if m else ""


def _phrase(phrase):
    body = r"\s+".join(re.escape(w) for w in phrase.split())
    return re.compile(rf"(?<!\w){body}(?!\w)")


def _emoji(text):
    return sum(1 for c in text if unicodedata.category(c) == "So" and ord(c) >= 0x2190)


def _rules(text, first_line=False, cta=True, looks=True):
    """The reasons a text fails, without its length. `looks`: em dashes and emoji (not for what is said)."""
    plain, reasons = _plain(text), []
    for phrase in read_phrases():
        if _phrase(phrase).search(plain):
            reasons.append(f"frase da AI: «{phrase}»")
    for pattern in CONTRASTS:
        hit = _found(pattern, plain)
        if hit:
            reasons.append(f"contrasto da AI: «{hit}»: di' la cosa e basta")
    if looks:
        dashes = text.count("—")
        if dashes > MAX_DASHES:
            reasons.append(f"trattini lunghi: {dashes} (al massimo {MAX_DASHES}): in italiano usa virgole e punti")
        emoji = _emoji(text)
        if emoji > MAX_EMOJI:
            reasons.append(f"emoji: {emoji} (al massimo {MAX_EMOJI})")
    for pattern in PROMISES:
        hit = _found(pattern, plain)
        if hit:
            reasons.append(f"promessa di guadagno: «{hit}»: niente cifre o garanzie che non puoi dimostrare")
    if cta:
        kinds = [kind for kind, pattern in CTAS.items() if re.search(pattern, plain)]
        if len(kinds) > 1:
            reasons.append(f"chiamate all'azione: {len(kinds)} ({', '.join(kinds)}): al massimo una")
    if first_line:
        first = text.split("\n", 1)[0].strip()
        if not first:
            reasons.append("hook: la prima riga è vuota: lì va l'hook")
        elif len(first) > FIRST_LINE:
            reasons.append(f"hook: la prima riga ha {len(first)} caratteri: IG ne mostra circa {FIRST_LINE} "
                           "prima di «altro», l'hook deve stare lì dentro")
    return reasons


def _length(words, secs, wps):
    said = words / wps
    if abs(said - secs) > secs * LENGTH_SLACK:
        return [f"durata: letto a voce dura circa {round(said)} s, la misura è {secs:g} s "
                f"(± {round(LENGTH_SLACK * 100)}%)"]
    return []


def check_text(text, secs=None, wps=WPS):
    """A caption, a description or any text: the rules, and its length read aloud when `secs` is given."""
    reasons = _rules(text, first_line=True)
    if secs:
        reasons += _length(len(_words(text)), secs, wps)
    return CopyResult(reasons)


def check_post(description, comment):
    """The texts of a Clip in the Consegna: the description and the first comment."""
    reasons = [f"descrizione: {r}" for r in _rules(description, first_line=True)]
    reasons += [f"primo commento: {r}" for r in _rules(comment, cta=False, looks=False)]
    return CopyResult(reasons)


# --- Script ------------------------------------------------------------------------------------------------------

def _need(data, key, where, check, what):
    value = data.get(key)
    if not check(value):
        raise ScriptError(f"{where}: \"{key}\": {what}")
    return value


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def load_script(path):
    """A Script (docs/adr/0008), checked: every field there and of the right kind, with a clear message."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ScriptError(f"lo script {path} non c'è")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ScriptError(f"{path} non è un JSON valido: {e}")
    where = path.name
    if not isinstance(data, dict):
        raise ScriptError(f"{where}: uno script è un oggetto JSON con {', '.join(sorted(SCRIPT_KEYS))}")
    extra = sorted(set(data) - SCRIPT_KEYS)
    if extra:
        raise ScriptError(f"{where}: campi non previsti: {', '.join(extra)} "
                          f"(ammessi: {', '.join(sorted(SCRIPT_KEYS))})")
    sid = _need(data, "id", where, lambda v: isinstance(v, str) and is_valid_id(v),
                "solo lettere, numeri, _ e -, senza spazi")
    fmt = _need(data, "format", where, lambda v: v in FORMATS, f"uno tra {', '.join(FORMATS)}")
    secs = _need(data, "target_secs", where,
                 lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 5 <= v <= 180,
                 "i secondi del reel, un numero tra 5 e 180")
    idea = _need(data, "idea", where, _text, "l'idea del reel in una frase")
    hooks = _need(data, "hooks", where, lambda v: isinstance(v, list) and v and all(_text(h) for h in v),
                  f"{HOOKS} versioni dell'hook, ognuna un testo")
    raw = _need(data, "beats", where, lambda v: isinstance(v, list) and v,
                "i punti del reel: [{\"text\": \"...\", \"improvise\": true|false}]")
    beats = []
    for n, b in enumerate(raw, 1):
        if not isinstance(b, dict) or set(b) - {"text", "improvise"} or not _text(b.get("text")) \
                or not isinstance(b.get("improvise", False), bool):
            raise ScriptError(f"{where}: \"beats\", punto {n}: ogni battuta è "
                              "{\"text\": \"...\", \"improvise\": true|false}")
        beats.append(Beat(b["text"].strip(), b.get("improvise", False)))
    cta = _need(data, "cta", where, lambda v: isinstance(v, str), "la chiamata all'azione, un testo (anche vuoto)")
    claims = _need(data, "claims", where, lambda v: isinstance(v, list),
                   "le affermazioni con la fonte: [{\"text\": \"...\", \"source\": \"...\"}]")
    for n, c in enumerate(claims, 1):
        if not isinstance(c, dict) or set(c) != {"text", "source"} or not _text(c["text"]) \
                or not _text(c["source"]):
            raise ScriptError(f"{where}: \"claims\", affermazione {n}: servono \"text\" e \"source\" "
                              "(da dove viene il numero o il fatto)")
    caption = _need(data, "caption", where, _text, "il testo del post")
    comment = _need(data, "comment", where, lambda v: _text(v) and v.strip().endswith("?") and len(v.strip()) >= 8,
                    "la domanda del primo commento, vera e specifica, finisce con ?")
    profile = data.get("profile", "")
    if not isinstance(profile, str):
        raise ScriptError(f"{where}: \"profile\": il nome del Profilo, un testo")
    return Script(path=path, id=sid, format=fmt, target_secs=secs, idea=idea.strip(),
                  hooks=[h.strip() for h in hooks], beats=beats, cta=cta.strip(), claims=claims,
                  caption=caption.strip(), comment=comment.strip(), profile=profile)


def _sentences(text):
    return [s for s in re.split(r"[.!?]+(?:\s+|$)", text.strip()) if s.strip()]


def _concrete(text):
    """A number, a name (a capital word that does not start a sentence) or an example."""
    if re.search(r"\d", text) or EXAMPLES.search(_plain(text)):
        return True
    for sentence in re.split(r"[.!?\n]+", text):
        for word in sentence.split()[1:]:
            if re.match(r"^[A-ZÀ-Ý][a-zà-ÿ'’]+", word):
                return True
    return False


def _numbers(text):
    """The numbers in a text, with their thousands separators taken out, in order."""
    out = []
    for n in re.findall(r"\d[\d.,]*\d|\d", text):
        n = re.sub(r"[.,](?=\d{3}\b)", "", n)
        if n not in out:
            out.append(n)
    return out


def check_script(script, wps=WPS):
    """A Script through the Cancello del copy: the hook, one idea, something concrete, every number with its
    source, the rules on what is said, the length read aloud, the caption and the first comment."""
    reasons = []
    if len(script.hooks) != HOOKS:
        reasons.append(f"hook: servono {HOOKS} versioni, ce ne sono {len(script.hooks)}")
    if len({_plain(h).strip(" .!?") for h in script.hooks}) < len(script.hooks):
        reasons.append("hook: due versioni uguali: scrivine una diversa")
    for n, hook in enumerate(script.hooks, 1):
        words = len(_words(hook))
        if words > HOOK_WORDS:
            reasons.append(f"hook {n}: {words} parole, al massimo {HOOK_WORDS} (si dice in 3–4 secondi)")
    if len(_sentences(script.idea)) > 1:
        reasons.append(f"più di un'idea: «idea» ha {len(_sentences(script.idea))} frasi: una sola idea per reel")
    if len(_words(script.idea)) > IDEA_WORDS:
        reasons.append(f"più di un'idea: «idea» ha {len(_words(script.idea))} parole, al massimo {IDEA_WORDS}")
    if len(script.beats) > MAX_BEATS:
        reasons.append(f"più di un'idea: {len(script.beats)} battute, al massimo {MAX_BEATS} per un reel")
    body = "\n".join([script.idea, *script.hooks, *(b.text for b in script.beats)])
    if not _concrete(body):
        reasons.append("niente di concreto: nessun numero, nome o esempio in idea, hook e battute")
    sourced = set(_numbers(" ".join(c["text"] for c in script.claims)))
    missing = [n for n in _numbers(body + "\n" + script.cta) if n not in sourced]
    if missing:
        reasons.append(f"numero senza fonte: {', '.join(missing)} (mettilo in claims con la fonte)")
    said = "\n".join([*(b.text for b in script.beats), script.cta])
    reasons += _rules("\n".join(script.hooks), cta=False, looks=False)
    reasons += _rules(said, looks=False)
    longest = max((len(_words(h)) for h in script.hooks), default=0)
    reasons += _length(longest + len(_words(said)), script.target_secs, wps)
    reasons += [f"caption: {r}" for r in _rules(script.caption, first_line=True)]
    reasons += [f"primo commento: {r}" for r in _rules(script.comment, cta=False, looks=False)]
    return CopyResult(list(dict.fromkeys(reasons)))


def _lines(text):
    """A text in teleprompter lines: broken where the voice breaks (commas, full stops), at most PROMPTER_WORDS
    words each."""
    out = []
    for piece in re.findall(r"[^,;:.!?]+[,;:.!?]*", text):
        words = piece.split()
        if not words:
            continue
        parts = -(-len(words) // PROMPTER_WORDS)            # lines of even length: no word left alone
        size = -(-len(words) // parts)
        out += [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    return out


def teleprompter(script, hook=1):
    """The text Bogdan reads while he records: the hook he chose, the beats (the ones to say a braccio marked),
    the call to action; one short line each, an empty line between beats."""
    if not 1 <= hook <= len(script.hooks):
        raise ScriptError(f"hook: scegli un numero da 1 a {len(script.hooks)}")
    lines = _lines(script.hooks[hook - 1]) + [""]
    for beat in script.beats:
        beat_lines = _lines(beat.text)
        if beat.improvise and beat_lines:
            beat_lines[0] = f"[A BRACCIO] {beat_lines[0]}"
        lines += beat_lines + [""]
    lines += _lines(script.cta)
    return "\n".join(lines).rstrip() + "\n"
