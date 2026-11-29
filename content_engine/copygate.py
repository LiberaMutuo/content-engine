"""Cancello del copy (docs/adr/0008): deterministic checks on every text Bogdan posts or says, before it reaches
him. Claude writes; this only says whether a text sounds like AI, promises money, asks for two things at once,
hides the hook or does not fit its length. The Script itself is in content_engine.script."""
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

AI_PHRASES = Path(__file__).resolve().parents[1] / "assets" / "copy" / "frasi_ai.txt"
WPS = 2.5                   # words a second read aloud, until the Profilo di voce gives Bogdan's own
LENGTH_SLACK = 0.20         # a text may be this much longer or shorter than its length
FIRST_LINE = 125            # characters shown of a caption before "altro": the hook has to end in there
HOOK_WORDS = 12             # an hook said in 3–4 seconds
HOOKS = 3
MAX_BEATS = 6               # more points than this in one reel are more than one idea
IDEA_WORDS = 25
MAX_DASHES = 2
MAX_EMOJI = 3
FACT_NUMBER = 10            # a bare number from here on is a fact and needs a source; below, only with a unit

CONTRASTS = [               # "non è solo X, è Y": the most recognisable shape of AI copy
    re.compile(r"\bnon è (?:solo|soltanto|semplicemente|più solo)\b[^.!?\n]{1,60}?[,;:—]\s*(?:ma )?è\b"),
    re.compile(r"\bit'?s not (?:just|only|simply)\b[^.!?\n]{1,60}?[,;:—]\s*(?:but )?it'?s\b"),
    re.compile(r"\bnot (?:just|only) [^.!?\n]{1,40}?,\s*but\b"),
]
_NUM = r"\d[\d.,]*"
_MONEY = r"(?:€|euro\b|eur\b|\$|dollari\b|dollars?\b|usd\b)"
_PERIOD = (r"(?:(?:al|a|per|ogni|all'|l'|/)\s*(?:singol[oa]\s+|single\s+)?"
           r"(?:mese|settimana|giorno|anno|month|week|day|year|mo|yr)\b"
           r"|mensil\w*|settimanal\w*|giornalier\w*|annu\w*|monthly|weekly|daily|yearly|annually)")
_AMOUNT = rf"(?:{_MONEY}\s*{_NUM}\s*(?:k\b|mila\b)?|{_NUM}\s*(?:k\b|mila\b)?\s*{_MONEY}|{_NUM}\s*(?:k\b|mila\b))"
MONEY = re.compile(_AMOUNT)
MONEY_PERIOD = re.compile(rf"(?P<amount>{_AMOUNT})(?:\s+[\w']+){{0,3}}\s*{_PERIOD}")
MADE_MONEY = re.compile(rf"\b(?:fai|faccio|facciamo|fate|fanno|fare|make|makes|making|made)\s+(?:[\w']+\s+){{0,2}}"
                        rf"{_AMOUNT}")                                    # "fai 5.000€", "made $10k"
MADE_PERIOD = re.compile(rf"\b(?:fai|faccio|facciamo|fate|fanno|fare|make|makes|making|made)\s+(?:[\w']+\s+){{0,2}}"
                         rf"(?P<amount>{_NUM})\s*(?:k\b|mila\b)?\s*{_PERIOD}")          # "faccio 3000 al mese"
EARN = re.compile(r"\b(?:guadagn\w*|incass\w*|port\w* a casa|entrat\w*|rendit\w*|fattur\w*|stipendi\w*|arriv\w* a"
                  r"|raggiung\w*|earn\w*|income|profits?|revenue|reach\w*|hit\w*)\b")
PRICE = re.compile(r"\b(?:cost\w*|prezz\w*|abbonament\w*|paghi|pagare|pagh\w*|quota|iscrizion\w*|tariff\w*|soli"
                   r"|affitt\w*|noleggi\w*|pacchett\w*|risparmi\w*|canone|rata|rate|listino|iva|prices?"
                   r"|subscriptions?|rent\w*|save|saving\w*)\b")
GUARANTEE = re.compile(r"\bgarant\w*|\bguarantee\w*")
DISCOUNT = re.compile(r"\b(?:scont\w*|rimbors\w*|discount\w*|refund\w*)\b")
_RESULT = r"(?:soldi|euro|€|\$|guadagn\w*|risultat\w*|views|visualizzazioni|follower\w*|money|income|results?)"
GUARANTEED = re.compile(rf"(?:\bgarant\w*|\bguarantee\w*)(?:\s+[\w']+){{0,2}}\s+\d*\s*{_RESULT}"
                        rf"|{_RESULT}(?:\s+[\w']+){{0,2}}\s+(?:garant\w*|guarantee\w*)")
PROMISES = [
    re.compile(r"\b(?:reddit\w*|rendit\w*|entrat\w*|guadagn\w*|income|soldi|money)\s+passiv\w*|\bpassive income\b"),
    re.compile(r"\b(?:soldi|guadagn\w*|money)\b[^.!?\n]{0,40}\b(?:facil\w*|easy)\b"
               r"|\b(?:facil\w*|easy)\b[^.!?\n]{0,40}\b(?:soldi|guadagn\w*|money)\b"),
    re.compile(r"\b(?:[4-7]|quattro|cinque|sei|sette) cifre\b|\b(?:five|six|seven|[5-7])[- ]figures?\b"
               r"|\b\w*mila (?:euro|€|dollari)|\bmille (?:euro|€|dollari)|\bmilion\w* di (?:euro|dollari)"),
    re.compile(r"\bget rich\b|\bdiventa(?:re)? ricc\w*|\bsenza (?:fare niente|sforzo|fatica)\b"
               r"|\bwithout (?:doing anything|any effort|effort)\b"),
]
CTAS = {
    "link in bio": r"\blink in (?:bio|descrizione)\b|\blink in (?:the )?(?:bio|description)\b",
    "segui": r"\bseguimi\b|\bseguici\b|\bsegui per (?:la parte|altr\w*|più|il seguito)\b|\bsegui (?:il (?:profilo|canale)|la pagina|questo (?:profilo|canale|account))\b"
             r"|\bfollow (?:me|us)\b|\bfollow for (?:more|part)\b|\bfollow @",
    "like": r"\b(?:metti|lascia(?:mi|te)?) (?:un )?like\b|\blike e segui\b|\blike (?:and|&) (?:follow|subscribe)\b"
            r"|\bsmash (?:that|the) like\b",
    "commenta": r"\bcommenta\b|\bscrivi(?:mi|melo|lo|celo)?\b[^.!?\n]{0,30}\bnei commenti\b|\bscrivi(?:mi)? qui sotto\b"
                r"|\bcomment (?:below|down below)\b|\bdrop (?:a|your) comment\b|\bin the comments\b",
    "salva": r"\bsalva(?:lo|la|telo|tela)\b|\bsalva (?:questo|questa|il post|il reel|il video)\b"
             r"|\bsave (?:this|it|for later)\b",
    "condividi": r"\bcondividi(?:lo|la)\b|\bcondividi con\b|\bmanda(?:lo|la) a\b|\bshare (?:this|it|with)\b"
                 r"|\bsend (?:this|it) to\b",
    "iscriviti": r"\biscriviti\b|\bsubscribe\b",
    "clicca": r"\bclicca (?:sul link|qui|il link)\b|\bclick (?:the link|here)\b",
    "tagga": r"\btagga\b|\btag (?:a friend|someone|your)\b",
    "messaggio": r"\bscrivimi in (?:privato|dm|direct)\b|\bmandami un (?:messaggio|dm|direct)\b|\bdm me\b"
                 r"|\bsend me a dm\b",
}
EXAMPLES = re.compile(r"\bper esempio\b|\bad esempio\b|\bfor example\b|\bfor instance\b")
ABBREVIATIONS = re.compile(r"\b(?:es|ecc|etc|vs|dott|sig|ing|avv|mr|mrs|dr|st|nr|e\.g|i\.e)\.", re.I)
NOT_NAMES = {"I", "I'm", "I've", "I'll", "I'd", "Ok", "OK"}
UNITS = (r"(?:%|€|\$|euro\b|dollari\b|k\b|mila\b|milion\w*|miliard\w*|ore\b|ora\b|minut\w*|second\w*|giorn\w*"
         r"|settiman\w*|mes[ei]\b|ann[oi]\b|views\b|visualizzazioni\b|follower\w*|iscritt\w*|client\w*|clip\b"
         r"|video\b|reel\b|volte\b|x\b|hours?\b|minutes?\b|days?\b|weeks?\b|months?\b|years?\b|subscribers?\b"
         r"|clients?\b|times\b)")


@dataclass
class CopyResult:
    reasons: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.reasons


@lru_cache(maxsize=1)
def read_phrases():
    """The AI phrases of assets/copy/frasi_ai.txt, one per line, comments left out (read once)."""
    lines = AI_PHRASES.read_text(encoding="utf-8").splitlines()
    return tuple(ln.strip() for ln in lines if ln.strip() and not ln.startswith("#"))


def _plain(text):
    return unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'").lower()


def words(text):
    """The words read aloud: an elision is one word (l'idea, dell'agenzia)."""
    return re.findall(r"\w+(?:['’]\w+)*", text)


def _phrase(phrase):
    body = r"\s+".join(re.escape(w) for w in phrase.split())
    return re.compile(rf"(?<!\w){body}(?!\w)")


def _emoji(text):
    """Emoji as people see them: a flag (two letters) or a joined family counts once."""
    count, letters, previous = 0, 0, ""
    for c in text:
        if 0x1F1E6 <= ord(c) <= 0x1F1FF:
            letters += 1
        elif unicodedata.category(c) == "So" and ord(c) >= 0x2190 and previous != "‍":
            count += 1
        previous = c
    return count + (letters + 1) // 2


def _promises(plain):
    """The money promises of a text, sentence by sentence (docs/adr/0008). Strict on purpose: a false alarm costs a
    rewrite, a promise that passes costs the trust of the audience.
    - an amount of money a period (a day, a week, a month, a year), unless the sentence says it is a price and
      nothing says it is earned;
    - an amount of money earned, a period or not ("ho guadagnato 12.000€ in 30 giorni");
    - an amount right after a verb of making ("fai 5.000€", "made $10k", "faccio 3000 al mese");
    - a guarantee next to money or results, or with an amount (a guaranteed discount is no promise);
    - figures in words ("tremila euro", "a 4 cifre", "six figures"), passive or easy money, getting rich."""
    hits = []
    for sentence in re.split(r"[.!?]+(?=\s|$)|\n+", plain):      # not inside 3.000 or 2,5
        money, period = MONEY.search(sentence), MONEY_PERIOD.search(sentence)
        earned = EARN.search(sentence)
        if period and (earned or not PRICE.search(sentence)):
            hits.append(period.group(0))
        elif money and earned:                                  # "ho guadagnato 12.000€ in 30 giorni"
            hits.append(money.group(0))
        for pattern in (MADE_MONEY, MADE_PERIOD):               # "fai 5.000€", "faccio 3000 al mese"
            made = pattern.search(sentence)
            if made:
                hits.append(made.group(0))
        if GUARANTEE.search(sentence) and (GUARANTEED.search(sentence) or money) and not DISCOUNT.search(sentence):
            hits.append(GUARANTEE.search(sentence).group(0))
    hits += [m.group(0) for pattern in PROMISES for m in [pattern.search(plain)] if m]
    return list(dict.fromkeys(h.strip() for h in hits))


def _rules(text, first_line=False, max_cta=1):
    """The reasons a text fails, without its length."""
    plain, reasons = _plain(text), []
    reasons += [f"frase da AI: «{p}»" for p in read_phrases() if _phrase(p).search(plain)]
    for pattern in CONTRASTS:
        hit = pattern.search(plain)
        if hit:
            reasons.append(f"contrasto da AI: «{hit.group(0).strip()}»: di' la cosa e basta")
    dashes = text.count("—") + text.count(" – ")          # a spaced en dash is a dash; 45–70 is a range
    if dashes > MAX_DASHES:
        reasons.append(f"trattini lunghi: {dashes} (al massimo {MAX_DASHES}): in italiano usa virgole e punti")
    emoji = _emoji(text)
    if emoji > MAX_EMOJI:
        reasons.append(f"emoji: {emoji} (al massimo {MAX_EMOJI})")
    reasons += [f"promessa di guadagno: «{h}»: niente cifre o garanzie che non puoi dimostrare (se è un prezzo, "
                "scrivilo: «costa», «abbonamento»)" for h in _promises(plain)]
    kinds = [kind for kind, pattern in CTAS.items() if re.search(pattern, plain)]
    if max_cta == 0 and kinds:
        reasons.append(f"chiamata all'azione: {', '.join(kinds)}: qui va una domanda, non un invito")
    elif len(kinds) > max_cta:
        reasons.append(f"chiamate all'azione: {len(kinds)} ({', '.join(kinds)}): al massimo {max_cta}")
    if first_line:
        first = text.split("\n", 1)[0].strip()
        lead = re.split(r"(?<=[.!?])\s", first, maxsplit=1)[0]
        if not first:
            reasons.append("hook: la prima riga è vuota: lì va l'hook")
        elif len(lead) > FIRST_LINE:
            reasons.append(f"hook: la prima frase ha {len(lead)} caratteri: prima di «altro» se ne vedono circa "
                           f"{FIRST_LINE}, l'hook deve finire lì dentro")
    return reasons


def _length(count, secs, wps):
    said = count / wps
    if abs(said - secs) > secs * LENGTH_SLACK:
        return [f"durata: letto a voce dura circa {round(said)} s, la misura è {secs:g} s "
                f"(± {round(LENGTH_SLACK * 100)}%)"]
    return []


def _post(text, comment, label):
    reasons = [f"{label}: {r}" for r in _rules(text, first_line=True)]
    return reasons + [f"primo commento: {r}" for r in _rules(comment, max_cta=0)]


def check_text(text, secs=None, wps=WPS):
    """A caption, a description or any text: the rules, and its length read aloud when `secs` is given."""
    reasons = _rules(text, first_line=True)
    if secs:
        reasons += _length(len(words(text)), secs, wps)
    return CopyResult(reasons)


def check_post(description, comment):
    """The texts of a Clip in the Consegna: the description and the first comment (a question, no invitation)."""
    return CopyResult(_post(description, comment, "descrizione"))


def _sentences(text):
    protected = ABBREVIATIONS.sub(lambda m: m.group(0)[:-1], text.strip())
    return [s for s in re.split(r"[.!?]+(?:\s+|$)", protected) if s.strip()]


def _concrete(text):
    """A number, an example, or a name: a capital word that does not start its sentence (not I'm, not CAPS)."""
    if re.search(r"\d", text) or EXAMPLES.search(_plain(text)):
        return True
    for sentence in re.split(r"[.!?]+(?=\s|$)|\n+", ABBREVIATIONS.sub(lambda m: m.group(0)[:-1], text)):
        tokens = [t.strip("\"'«»()[],;:") for t in sentence.split() if re.search(r"[^\W\d_]", t)]
        for word in tokens[1:]:
            if word not in NOT_NAMES and not word.isupper() and re.match(r"^[A-ZÀ-Ý][a-zà-ÿ'’]+$", word):
                return True
    return False


def _number(raw):
    return re.sub(r"[.,](?=\d{3}\b)", "", raw)


def facts(text):
    """The numbers of a text that state a fact, in order: with a unit (7 ore, 40%, 3.000€) or from FACT_NUMBER up.
    Times (17:30), dates (28/11) and small counts (3 errori, 1 to 1) are left out."""
    out = []
    for m in re.finditer(rf"(?<![\w:.,/])(\d+(?:[.,]\d+)*)((?:[:/]\d+)+)?(\s*{UNITS})?", text, re.I):
        raw, clock, unit = m.groups()
        if clock:
            continue
        n = _number(raw)
        try:
            big = float(n.replace(",", ".")) >= FACT_NUMBER
        except ValueError:
            big = False
        if (unit or big) and n not in out:
            out.append(n)
    return out


def check_script(script, wps=WPS):
    """A Script through the Cancello del copy: the hooks, one idea, something concrete, every fact with its source,
    the rules on what is said, the length read aloud, the caption and the first comment."""
    reasons = []
    if len(script.hooks) != HOOKS:
        reasons.append(f"hook: servono {HOOKS} versioni, ce ne sono {len(script.hooks)}")
    if len({_plain(h).strip(" .!?") for h in script.hooks}) < len(script.hooks):
        reasons.append("hook: due versioni uguali: scrivine una diversa")
    for n, hook in enumerate(script.hooks, 1):
        count = len(words(hook))
        if count > HOOK_WORDS:
            reasons.append(f"hook {n}: {count} parole, al massimo {HOOK_WORDS} (si dice in 3–4 secondi)")
    if len(_sentences(script.idea)) > 1:
        reasons.append(f"più di un'idea: «idea» ha {len(_sentences(script.idea))} frasi: una sola idea per reel")
    if len(words(script.idea)) > IDEA_WORDS:
        reasons.append(f"più di un'idea: «idea» ha {len(words(script.idea))} parole, al massimo {IDEA_WORDS}")
    if len(script.beats) > MAX_BEATS:
        reasons.append(f"più di un'idea: {len(script.beats)} battute, al massimo {MAX_BEATS} per un reel")
    body = "\n".join([script.idea, *script.hooks, *(b.text for b in script.beats)])
    if not _concrete(body):
        reasons.append("niente di concreto: nessun numero, nome o esempio in idea, hook e battute")
    sourced = {_number(n) for c in script.claims for n in re.findall(r"\d+(?:[.,]\d+)*", c.text)}
    missing = [n for n in facts(body + "\n" + script.cta) if n not in sourced]
    if missing:
        reasons.append(f"numero senza fonte: {', '.join(missing)} (mettilo in claims con la fonte)")
    said = "\n".join([*(b.text for b in script.beats), script.cta])
    reasons += [f"hook: {r}" for r in _rules("\n".join(script.hooks))]
    reasons += [f"parlato: {r}" for r in _rules(said)]
    longest = max((len(words(h)) for h in script.hooks), default=0)
    reasons += _length(longest + len(words(said)), script.target_secs, wps)
    reasons += _post(script.caption, script.comment, "caption")
    return CopyResult(list(dict.fromkeys(reasons)))
