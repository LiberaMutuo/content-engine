"""Moments: from a Trascrizione and a volume track to a Shortlist of candidate windows for Claude to choose from.
Adapted from wastedclips-studio (find_moments.py): utterances scored by strong words, punctuation, repeated
words and volume peaks; a window grows around the strongest ones; promotions are pushed down.
The code does not choose: it ranks and explains, Claude reads the text and looks at the previews."""
import re
import statistics
import unicodedata
from dataclasses import dataclass, field

# strong words, by language; a word counts once per occurrence (accents ignored, lowercase)
STRONG_WORDS = {
    # italiano
    "incredibile": 1.6, "assurdo": 1.6, "assurda": 1.6, "pazzesco": 1.6, "pazzesca": 1.6, "follia": 1.4,
    "oddio": 1.5, "aiuto": 1.4, "aspetta": 1.2, "aspettate": 1.2, "guarda": 1.0, "guardate": 1.0,
    "segreto": 1.6, "errore": 1.2, "sbagliato": 1.2, "verita": 1.2, "vergogna": 1.2, "mai": 0.6,
    "gratis": 0.8, "soldi": 0.8, "problema": 0.8, "attenzione": 1.0, "dai": 0.6, "no": 1.0,
    # english
    "oh": 1.0, "god": 1.5, "wow": 1.5, "what": 1.2, "wait": 1.2, "way": 0.8, "holy": 2.0, "crazy": 1.6,
    "insane": 2.0, "look": 1.0, "help": 1.4, "dead": 1.2, "secret": 1.6, "never": 0.6, "unreal": 1.6,
    "scary": 1.4, "funny": 1.0, "bro": 1.2, "lmao": 1.5, "mistake": 1.2, "truth": 1.2, "money": 0.8,
    # romana
    "incredibil": 1.6, "nebunie": 1.4, "doamne": 1.5, "uite": 1.0, "stai": 1.0, "nu": 1.0, "adevarul": 1.2,
    # espanol
    "increible": 1.6, "locura": 1.4, "dios": 1.2, "mira": 1.0, "espera": 1.2, "verdad": 1.2,
}
PROMO = ("iscriv", "subscribe", "abonea", "suscrib", "suscrí", "link in bio", "link nella bio",
         "link in descrizione", "link in description", "codice sconto", "discount code", "sponsor",
         "giveaway", "follow me", "seguitemi")
MUTE_LUFS = -50.0
DEAD_MIN = 1.5


@dataclass
class Candidate:
    start: float
    end: float
    text: str
    score: float
    reason: str
    signals: dict = field(default_factory=dict)
    dead: list = field(default_factory=list)       # [(start, end, "pausa" | "muto")], Sorgente time


def _token(word):
    plain = unicodedata.normalize("NFKD", word.lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in plain if not unicodedata.combining(c)))


def _is_promo(text):
    t = text.lower()
    return any(p in t for p in PROMO)


def mmss(t):
    t = int(round(t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def utterances(words, gap=0.7):
    """Words grouped into utterances: a new one after a pause longer than `gap` or a sentence end."""
    out, cur = [], []
    for w in words:
        if cur and (w[0] - cur[-1][1] > gap or re.search(r"[.!?]$", cur[-1][2])):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


class _Volume:
    """The momentary loudness track with its statistics, ignoring silence."""

    def __init__(self, track):
        self.track = track
        voiced = [v for _, v in track if v > MUTE_LUFS] or [-25.0]
        self.mean = statistics.fmean(voiced)
        self.median = statistics.median(voiced)
        self.std = statistics.pstdev(voiced) or 1.0

    def peak(self, a, b):
        vals = [(v, t) for t, v in self.track if a <= t <= b]
        return max(vals) if vals else (None, None)

    def mute_runs(self, a, b):
        runs, run_start, last = [], None, None
        for t, v in self.track:
            if t < a or t > b:
                continue
            if v <= MUTE_LUFS:
                run_start = t if run_start is None else run_start
                last = t
            elif run_start is not None:
                runs.append((run_start, t))
                run_start = None
        if run_start is not None:
            runs.append((run_start, last + 0.1))
        return [(round(float(s), 2), round(float(e), 2), "muto") for s, e in runs if e - s > DEAD_MIN]


def _score_utterance(utt, vol):
    s = 0.0
    tokens = [_token(w[2]) for w in utt]
    for w, tok in zip(utt, tokens):
        s += STRONG_WORDS.get(tok, 0.0)
        s += 0.8 if w[2].endswith("!") else 0.4 if w[2].endswith("?") else 0.0
    s += 0.5 * sum(1 for a, b in zip(tokens, tokens[1:]) if a == b and a)
    peak, _ = vol.peak(utt[0][0] - 0.2, utt[-1][1] + 0.2)
    if peak is not None:
        s += max(0.0, (peak - vol.mean) / vol.std) * 0.9
    return s


def _window(utts, i, duration, min_len, max_len, lead=0.9, tail=1.2):
    """Grow a window from utterance `i`: forward until it is long enough and a sentence or a long pause ends it,
    then backwards if the Sorgente ends too soon. Returns (start, end)."""
    start, end, j = max(0.0, utts[i][0][0] - lead), utts[i][-1][1], i
    while j + 1 < len(utts):
        nxt = utts[j + 1]
        if nxt[0][0] - end > 3.0 and end - start >= min_len:
            break
        if nxt[-1][1] + tail - start > max_len:
            break
        end, j = nxt[-1][1], j + 1
        if end - start >= 25 and re.search(r"[.!?]$", utts[j][-1][2]):
            break
    end = min(duration, end + tail)
    if end - start < min_len:
        start = max(0.0, end - min_len)
    return round(start, 2), round(end, 2)


def _dead(words, vol, a, b):
    """Pauses longer than 1.5 s between words, and mute stretches, inside [a, b]."""
    inside = [w for w in words if a <= w[0] and w[1] <= b]
    dead = vol.mute_runs(a, b)
    points = [a] + [x for w in inside for x in (w[0], w[1])] + [b]
    for gap_start, gap_end in zip(points[0::2], points[1::2]):
        if gap_end - gap_start > DEAD_MIN:
            dead.append((round(float(gap_start), 2), round(float(gap_end), 2), "pausa"))
    return sorted(dead)


def _describe(signals, vol_peak_at, strong, promo, scenes):
    parts = []
    if signals["volume_peak_db"] >= 6:
        parts.append(f"picco di volume +{signals['volume_peak_db']:.0f} dB a {mmss(vol_peak_at)}")
    if signals["exclamations"]:
        n = signals["exclamations"]
        parts.append(f"{n} esclamazion{'e' if n == 1 else 'i'}")
    if signals["questions"]:
        n = signals["questions"]
        parts.append(f"{n} domand{'a' if n == 1 else 'e'}")
    if signals["repeats"]:
        parts.append("parole ripetute")
    if strong:
        parts.append("parole forti: " + ", ".join(strong[:4]))
    if signals["fast_speech"]:
        parts.append(f"parlato veloce ({signals['words_per_second']:.1f} parole/s)")
    if scenes:
        parts.append(f"{scenes} cambi di scena")
    if promo:
        parts.append("contiene una promo (iscriviti, link, sponsor): probabilmente da scartare")
    return "; ".join(parts) or "parlato continuo, nessun segnale forte"


def build_shortlist(words, loudness, duration, scenes=(), max_candidates=12, min_len=15.0, max_len=60.0):
    """Candidate windows, best first, never overlapping. `words` is the Trascrizione ([start, end, text]),
    `loudness` the momentary loudness [(t, LUFS)], `scenes` the scene-change times."""
    if not words:
        return []
    vol = _Volume(loudness)
    utts = utterances(words)
    scored = sorted(((-_score_utterance(u, vol), k) for k, u in enumerate(utts)
                     if not _is_promo(" ".join(w[2] for w in u))))
    rates = [len(u) / max(0.3, u[-1][1] - u[0][0]) for u in utts if len(u) > 2]
    median_rate = statistics.median(rates) if rates else 2.5
    utt_scores = {k: -s for s, k in scored}

    taken, cands = [], []
    for _, k in scored:
        if len(cands) >= max_candidates:
            break
        a, b = _window(utts, k, duration, min_len, max_len)
        if any(not (b <= t0 or a >= t1) for t0, t1 in taken):
            continue
        taken.append((a, b))
        inside = [w for w in words if a <= w[0] < b]
        text = " ".join(w[2] for w in inside)
        tokens = [_token(w[2]) for w in inside]
        strong = sorted({w[2].strip("!?.,").lower() for w, t in zip(inside, tokens) if STRONG_WORDS.get(t, 0) >= 1.2})
        peak, peak_at = vol.peak(a, b)
        talk = (inside[-1][1] - inside[0][0]) if inside else 0.0
        wps = len(inside) / talk if talk > 0 else 0.0
        promo = _is_promo(text)
        in_scenes = sum(1 for t in scenes if a <= t <= b)
        signals = {                     # plain Python types: the Shortlist is saved as JSON
            "volume_peak_db": round(float(peak - vol.median) if peak is not None else 0.0, 1),
            "words_per_second": round(float(wps), 2),
            "fast_speech": bool(wps > median_rate * 1.3),
            "exclamations": sum(1 for w in inside if w[2].endswith("!")),
            "questions": sum(1 for w in inside if w[2].endswith("?")),
            "repeats": sum(1 for x, y in zip(tokens, tokens[1:]) if x == y and x),
            "scene_changes": in_scenes,
            "promo": promo,
        }
        best = max((utt_scores.get(j, 0.0) for j, u in enumerate(utts) if a <= u[0][0] < b), default=0.0)
        score = best + 0.2 * in_scenes - (10.0 if promo else 0.0)
        cands.append(Candidate(start=float(a), end=float(b), text=text, score=round(float(score), 2),
                               reason=_describe(signals, peak_at or a, strong, promo, in_scenes),
                               signals=signals, dead=_dead(words, vol, a, b)))
    return sorted(cands, key=lambda c: (-c.score, c.start))
