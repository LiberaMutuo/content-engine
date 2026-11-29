"""Moments: from a Trascrizione and a volume track to a Shortlist of candidate windows for Claude to choose from.
Adapted from wastedclips-studio (find_moments.py): utterances scored by strong words, punctuation, repeated
words and volume peaks; a window grows around the strongest ones, build-up included; promotions sink.
The code does not choose: it ranks and explains, Claude reads the text and looks at the previews."""
import bisect
import re
import statistics
import unicodedata
from dataclasses import dataclass, field

# strong words by language, accents ignored, lowercase; each occurrence counts
STRONG_WORDS = {
    # Italian
    "incredibile": 1.6, "assurdo": 1.6, "assurda": 1.6, "pazzesco": 1.6, "pazzesca": 1.6, "follia": 1.4,
    "oddio": 1.5, "aiuto": 1.4, "aspetta": 1.2, "aspettate": 1.2, "guarda": 1.0, "guardate": 1.0,
    "segreto": 1.6, "errore": 1.2, "sbagliato": 1.2, "verita": 1.2, "vergogna": 1.2, "mai": 0.6,
    "gratis": 0.8, "soldi": 0.8, "problema": 0.8, "attenzione": 1.0, "dai": 0.6, "no": 1.0,
    # English
    "oh": 1.0, "god": 1.5, "wow": 1.5, "what": 1.2, "wait": 1.2, "way": 0.8, "holy": 2.0, "crazy": 1.6,
    "insane": 2.0, "look": 1.0, "help": 1.4, "dead": 1.2, "secret": 1.6, "never": 0.6, "unreal": 1.6,
    "scary": 1.4, "funny": 1.0, "bro": 1.2, "lmao": 1.5, "mistake": 1.2, "truth": 1.2, "money": 0.8,
    # Romanian
    "incredibil": 1.6, "nebunie": 1.4, "doamne": 1.5, "uite": 1.0, "stai": 1.0, "nu": 1.0, "adevarul": 1.2,
    # Spanish
    "increible": 1.6, "locura": 1.4, "dios": 1.2, "mira": 1.0, "espera": 1.2, "verdad": 1.2,
}
# promotions and calls to action: whole phrases, so ordinary talk about Instagram or a school bell is not promo
PROMO = [re.compile(p) for p in (
    # Italian
    r"\biscriv(iti|etevi)\b", r"\b(attiva|attivate|attivare) la campanella\b", r"\blink (in|nella) (bio|descrizione)\b",
    r"\bcodice sconto\b", r"\b(metti|mettete|lascia|lasciate) (un |il )?like\b", r"\bseguit(e|emi)\b",
    r"\bseguimi su\b", r"\b(entra|entrate|unisciti|unitevi) (nel|al|nella) (mio |nostro )?discord\b",
    r"\bsponsorizzat[oa] da\b", r"\bgiveaway\b",
    # English
    r"\bsubscribe\b", r"\blink in (the |my )?(bio|description)\b", r"\b(discount|promo) code\b",
    r"\b(hit|smash|press|tap) (that|the) (follow|like|heart|subscribe|bell)\b", r"\bgo to twitch\b",
    r"\bfollow (me )?on (twitch|instagram|tiktok|youtube|twitter|kick)\b", r"\bturn on (post )?notifications\b",
    r"\bjoin (the|my|our) discord\b", r"\bsponsored by\b", r"\btwitch prime\b", r"\bsuper ?chat\b",
    # Romanian, Spanish
    r"\baboneaz[aă]-te\b", r"\babona[țt]i-v[aă]\b", r"\bsuscr[ií]be(te|os)\b",
)]
MUTE_LUFS = -50.0
DEAD_MIN = 1.5
SETUP = 6.0          # seconds of build-up kept before the strongest utterance
LONG_GAP = 3.0       # a pause longer than this ends a window (or stops the build-up)


@dataclass
class Candidate:
    start: float
    end: float
    text: str
    score: float
    reason: str
    signals: dict = field(default_factory=dict)
    dead: list = field(default_factory=list)       # [(start, end, "mute" | "no_speech")], Sorgente time
    words: list = field(default_factory=list)      # [[start, end, text]] inside the window, for the Ricetta


def _token(word):
    plain = unicodedata.normalize("NFKD", word.lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in plain if not unicodedata.combining(c)))


def is_promo(text):
    t = text.lower()
    return any(p.search(t) for p in PROMO)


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
    """The momentary loudness track (sorted by time) with its statistics, ignoring silence."""

    def __init__(self, track):
        track = sorted(track)
        self.times = [t for t, _ in track]
        self.values = [v for _, v in track]
        voiced = [v for v in self.values if v > MUTE_LUFS] or [-25.0]
        self.mean = statistics.fmean(voiced)
        self.median = statistics.median(voiced)
        self.std = statistics.pstdev(voiced) or 1.0

    def _span(self, a, b):
        return bisect.bisect_left(self.times, a), bisect.bisect_right(self.times, b)

    def peak(self, a, b):
        i, j = self._span(a, b)
        if i >= j:
            return None, None
        k = max(range(i, j), key=self.values.__getitem__)
        return self.values[k], self.times[k]

    def mute_runs(self, a, b):
        i, j = self._span(a, b)
        runs, run_start = [], None
        for k in range(i, j):
            if self.values[k] <= MUTE_LUFS:
                run_start = self.times[k] if run_start is None else run_start
            elif run_start is not None:
                runs.append((run_start, self.times[k]))
                run_start = None
        if run_start is not None:
            runs.append((run_start, min(b, self.times[j - 1] + 0.1)))
        return runs


def _score_utterance(utt, vol):
    """Strong words (each word counted at most twice: Whisper sometimes loops on one word), punctuation,
    repeated words (at most 3) and the volume peak against the whole Sorgente."""
    s, seen = 0.0, {}
    tokens = [_token(w[2]) for w in utt]
    for w, tok in zip(utt, tokens):
        seen[tok] = seen.get(tok, 0) + 1
        if seen[tok] <= 2:
            s += STRONG_WORDS.get(tok, 0.0)
        s += 0.8 if w[2].endswith("!") else 0.4 if w[2].endswith("?") else 0.0
    s += 0.5 * min(3, sum(1 for a, b in zip(tokens, tokens[1:]) if a == b and a))
    peak, _ = vol.peak(utt[0][0] - 0.2, utt[-1][1] + 0.2)
    if peak is not None:
        s += max(0.0, (peak - vol.mean) / vol.std) * 0.9
    return s


def _window(utts, i, duration, min_len, max_len, lead=0.9, tail=1.2):
    """The window around utterance `i`: back over the build-up (up to SETUP seconds of close utterances),
    forward until a sentence or a long pause ends it, never longer than `max_len`. If it is shorter than
    `min_len` it grows forward, then backwards when the Sorgente ends. Returns (start, end)."""
    first = i
    while (first > 0 and utts[i][0][0] - utts[first - 1][0][0] <= SETUP
           and utts[first][0][0] - utts[first - 1][-1][1] <= LONG_GAP):
        first -= 1
    start, end, j = max(0.0, utts[first][0][0] - lead), utts[i][-1][1], i
    while j + 1 < len(utts):
        nxt = utts[j + 1]
        if nxt[0][0] - end > LONG_GAP and end - start >= min_len:
            break
        if nxt[-1][1] + tail - start > max_len:
            break
        end, j = nxt[-1][1], j + 1
        if end - start >= 25 and re.search(r"[.!?]$", utts[j][-1][2]):
            break
    end = min(duration, end + tail, start + max_len)
    if end - start < min_len:
        end = min(duration, start + min_len)
    if end - start < min_len:
        start = max(0.0, end - min_len)
    return round(start, 2), round(end, 2)


def _subtract(spans, holes):
    """Parts of `spans` not covered by `holes` (both lists of (a, b))."""
    out = []
    for a, b in spans:
        pieces = [(a, b)]
        for ha, hb in holes:
            pieces = [p for x, y in pieces for p in ((x, min(y, ha)), (max(x, hb), y)) if p[1] > p[0]]
        out += pieces
    return out


def _dead(words, vol, a, b):
    """Inside [a, b]: silent stretches ("mute") and stretches with sound but no words ("no_speech"), each
    longer than 1.5 s, never overlapping. In talk both are cut; in gameplay "no_speech" is often action."""
    mute = [(s, e) for s, e in vol.mute_runs(a, b) if e - s > DEAD_MIN]
    heard = [(max(a, w[0]), min(b, w[1])) for w in words if w[1] > a and w[0] < b]    # words cut by the edges too
    edges = [a] + [x for w in heard for x in w] + [b]
    gaps = [(x, y) for x, y in zip(edges[0::2], edges[1::2]) if y - x > DEAD_MIN]
    dead = [(s, e, "mute") for s, e in mute]
    dead += [(s, e, "no_speech") for s, e in _subtract(gaps, mute) if e - s > DEAD_MIN]
    return sorted((round(float(s), 2), round(float(e), 2), kind) for s, e, kind in dead)


def _describe(signals, peak_at, strong):
    parts = []
    if signals["volume_peak_db"] >= 6:
        parts.append(f"picco di volume +{signals['volume_peak_db']:.0f} dB a {mmss(peak_at)}")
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
    if signals["scene_changes"]:
        parts.append(f"{signals['scene_changes']} cambi di scena")
    if signals["promo"]:
        parts.append("contiene una promo o un invito (iscriviti, follow, link, sponsor): probabilmente da scartare")
    return "; ".join(parts) or "parlato continuo, nessun segnale forte"


def build_shortlist(words, loudness, duration, scenes=(), max_candidates=12, min_len=15.0, max_len=60.0):
    """Candidate windows, best first, never overlapping. `words` is the Trascrizione ([start, end, text]),
    `loudness` the momentary loudness [(t, LUFS)], `scenes` the scene-change times."""
    if not words:
        return []
    vol = _Volume(loudness)
    utts = utterances(words)
    utt_score = {k: _score_utterance(u, vol) for k, u in enumerate(utts)
                 if not is_promo(" ".join(w[2] for w in u))}
    starts = [u[0][0] for u in utts]
    rates = [len(u) / max(0.3, u[-1][1] - u[0][0]) for u in utts if len(u) > 2]
    median_rate = statistics.median(rates) if rates else 2.5
    word_starts = [w[0] for w in words]
    scenes = sorted(scenes)

    taken, cands = [], []
    for k in sorted(utt_score, key=lambda k: (-utt_score[k], k)):
        if len(cands) >= max_candidates:
            break
        a, b = _window(utts, k, duration, min_len, max_len)
        if any(not (b <= t0 or a >= t1) for t0, t1 in taken):
            continue
        taken.append((a, b))
        inside = words[bisect.bisect_left(word_starts, a):bisect.bisect_left(word_starts, b)]
        text = " ".join(w[2] for w in inside)
        tokens = [_token(w[2]) for w in inside]
        strong = sorted({w[2].strip("!?.,").lower() for w, t in zip(inside, tokens) if STRONG_WORDS.get(t, 0) >= 1.2})
        peak, peak_at = vol.peak(a, b)
        talk = (inside[-1][1] - inside[0][0]) if inside else 0.0
        wps = float(len(inside) / talk) if talk > 0 else 0.0
        in_scenes = bisect.bisect_right(scenes, b) - bisect.bisect_left(scenes, a)
        signals = {                     # plain Python types: the Shortlist is saved as JSON
            "volume_peak_db": round(float(peak - vol.median) if peak is not None else 0.0, 1),
            "words_per_second": round(wps, 2),
            "fast_speech": bool(wps > median_rate * 1.3),
            "exclamations": sum(1 for w in inside if w[2].endswith("!")),
            "questions": sum(1 for w in inside if w[2].endswith("?")),
            "repeats": sum(1 for x, y in zip(tokens, tokens[1:]) if x == y and x),
            "scene_changes": in_scenes,
            "promo": is_promo(text),
        }
        lo, hi = bisect.bisect_left(starts, a), bisect.bisect_left(starts, b)
        best = max((utt_score.get(j, 0.0) for j in range(lo, hi)), default=0.0)
        score = best + 0.2 * in_scenes - (10.0 if signals["promo"] else 0.0)
        cands.append(Candidate(start=float(a), end=float(b), text=text, score=round(float(score), 2),
                               reason=_describe(signals, peak_at if peak_at is not None else a, strong),
                               signals=signals, dead=_dead(words, vol, a, b),
                               words=[[float(s), float(e), t] for s, e, t in inside]))
    return sorted(cands, key=lambda c: (-c.score, c.start))
