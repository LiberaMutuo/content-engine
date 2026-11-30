"""The Taglio of a girato (docs/adr/0009): from its word-by-word Trascrizione, what of Bogdan's takes is kept.
- pauses longer than PAUSE go, with a little air left around the words;
- ripartenze: a stretch said again from its start, within MAX_GAP seconds, goes; the last version stays. The
  restart says the whole attempt again, or the attempt ends broken off ("...", a word cut in half): two complete
  phrases that only start alike (a list, a contrast) are not a restart, and are pointed out when they are sentences;
- a retake left halfway ("...") after a complete version of the same sentence goes;
- fillers (ehm, uhm...) go only when asked.
What is doubtful (a word that lasts too long, a sentence broken off and kept) is pointed out for Claude, who
reads TAGLIO.md and corrects the proposed Ricetta before the montaggio."""
import difflib
import re
from dataclasses import dataclass

from content_engine.errors import FootageError
from content_engine.quality import count

PAUSE = 0.45            # a gap between words longer than this is cut
PAD_BEFORE = 0.08       # air kept before the first word of a segment
PAD_AFTER = 0.15        # and after its last word
MIN_MATCH = 3           # words a restart says again, at least
ANCHOR = 2              # its first words, exactly
MAX_TAIL = 2            # words of a broken-off attempt the restart may leave out (where Bogdan stumbled)
NEAR = 0.75             # a word heard a little differently in the two takes ("oggi", "ogni") is the same word
NEAR_LETTERS = 4        # if both have at least these letters
MAX_ATTEMPT = 30        # words of an attempt, at most
MAX_GAP = 30.0          # seconds between an attempt and its restart, at most
LONG_WORD = 1.2         # a word longer than this may hide speech the Trascrizione did not write
SENTENCE_PAUSE = 1.0    # a pause this long ends a sentence, even with no punctuation
FILLERS = frozenset({"ehm", "eh", "ehh", "emm", "mmh", "uhm", "um", "umm", "uh", "mm", "mmm", "hmm"})
STUMBLE = ("...", "…", "-", "–", "—")
FINAL = (".", "!", "?")
KEPT, PAUSED = "tenuta", "pausa"
RESTART, HALFWAY, FILLER = "ripartenza", "ripresa lasciata a metà", "intercalare"
NO_WORDS = "suono senza parole"
PLURALS = {PAUSED: "pause", RESTART: "ripartenze", HALFWAY: "riprese lasciate a metà", FILLER: "intercalari",
           NO_WORDS: "suoni senza parole"}


@dataclass(frozen=True)
class Part:
    """A stretch of the girato: kept (KEPT), or removed and why."""
    start: float
    end: float
    text: str
    reason: str


@dataclass
class Cut:
    words: list             # the Trascrizione, [[start, end, text]]
    keep: list              # one bool per word
    segments: list          # [[a, b]] seconds of the girato: the proposed Ricetta
    parts: list             # Part, the whole girato in time order
    notes: list             # what Claude should look at
    duration: float

    @property
    def kept_text(self):
        return " ".join(w[2] for w, k in zip(self.words, self.keep) if k)

    @property
    def kept_secs(self):
        return sum(b - a for a, b in self.segments)

    @property
    def removed(self):
        return [p for p in self.parts if p.reason != KEPT]


def _norm(text):
    return re.sub(r"[^\w']+", "", text.lower()).strip("'")


def _stumbles(text):
    return text.rstrip().endswith(STUMBLE)


def _final(text):
    return text.endswith(FINAL) and not _stumbles(text)


def _same(a, b):
    """Two normalized words that are the same, or nearly (one take misheard): never a short word."""
    return a == b or (min(len(a), len(b)) >= NEAR_LETTERS and difflib.SequenceMatcher(None, a, b).ratio() >= NEAR)


def _prefix(attempt, restart):
    """How many words of `attempt` `restart` says again from its start, and how many of them only nearly."""
    said = near = 0
    for a, b in zip(attempt, restart):
        if not _same(a, b):
            break
        said, near = said + 1, near + (a != b)
    return said, near


def _sentences(words, content):
    """The words `content` in sentences, up to a final or broken-off word or a long pause: [(indices, broken)].
    Broken: it ends with "..." or "-", or it is the last and has no final punctuation."""
    out, cur = [], []
    for i in content:
        if cur and words[i][0] - words[cur[-1]][1] > SENTENCE_PAUSE:
            out.append(cur)
            cur = []
        cur.append(i)
        if _final(words[i][2]) or _stumbles(words[i][2]):
            out.append(cur)
            cur = []
    out = out + [cur] if cur else out
    return [(s, _stumbles(words[s[-1]][2]) or (k == len(out) - 1 and not _final(words[s[-1]][2])))
            for k, s in enumerate(out)]


def _broken_from(words, content, y):
    """Whether the sentence that starts at content[y] breaks off."""
    return _sentences(words, content[y:])[0][1]


def _restart(words, seq, content):
    """The first ripartenza among the words `content` (indices of `words`; `seq` are their normalized texts):
    (x, y) when content[x:y] is an attempt that content[y:] says again, or None.
    The restart says again the whole attempt, or all of it but a tail of at most MAX_TAIL words when the attempt
    breaks off ("...", or its last word cut in half); a word of the attempt that ends a sentence is said again
    exactly (otherwise it is a complete sentence that went elsewhere); and the restart does not break off itself
    (then the complete version is the attempt, see _halfway)."""
    for x in range(len(seq) - MIN_MATCH):
        for y in range(x + MIN_MATCH, min(len(seq), x + MAX_ATTEMPT + 1)):
            if seq[y:y + ANCHOR] != seq[x:x + ANCHOR]:
                continue
            if any(words[content[k + 1]][0] - words[content[k]][1] > MAX_GAP for k in range(x, y)):
                break
            said, near = _prefix(seq[x:y], seq[y:])
            tail = y - x - said
            if said < MIN_MATCH or near + tail > MAX_TAIL:
                continue
            last = words[content[y - 1]][2]
            cut_short, whole = seq[x + said], seq[y + said] if y + said < len(seq) else ""
            halved = tail == 1 and len(cut_short) >= 2 and whole.startswith(cut_short) and whole != cut_short
            if tail and not (_stumbles(last) or halved):
                continue
            if any(_final(words[content[x + k]][2]) and (k >= said or seq[x + k] != seq[y + k]) for k in range(y - x)):
                continue
            if _broken_from(words, content, y):
                continue
            return x, y
    return None


def _halfway(words, norms, content):
    """Sentences broken off that say again the start of a complete one said just before: [(first, last)]."""
    sentences, out = _sentences(words, content), []
    for k, (s, broken) in enumerate(sentences):
        if not broken:
            continue
        for e, e_broken in reversed(sentences[:k]):
            if words[s[0]][0] - words[e[-1]][1] > MAX_GAP:
                break
            if e_broken:
                continue
            said, near = _prefix([norms[i] for i in s], [norms[i] for i in e])
            if said >= MIN_MATCH and near + len(s) - said <= MAX_TAIL:
                out.append((s[0], s[-1]))
                break
    return out


def _alike_sentences(words, norms, content):
    """Notes on complete sentences, one after the other, that start alike and differ by a word or two: the same
    sentence said again with a correction, or a contrast. The Taglio keeps both: Claude decides."""
    notes, sentences = [], _sentences(words, content)
    for (e, e_broken), (f, f_broken) in zip(sentences, sentences[1:]):
        a, b = [norms[i] for i in e], [norms[i] for i in f]
        if e_broken or f_broken or len(a) < MIN_MATCH or a[:ANCHOR] != b[:ANCHOR]:
            continue
        blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
        if len(a) - sum(m.size for m in blocks) <= MAX_TAIL:
            notes.append(f"{words[e[0]][0]:.2f} s: «{_text(words, e)}» e poi «{_text(words, f)}» cominciano uguali: "
                         "se è la stessa frase ridetta, togli la prima dai segmenti")
    return notes


def _text(words, indices):
    return " ".join(words[i][2] for i in indices)


def _segments(words, reason, pause, duration):
    """Runs of kept words with no removed word and no long pause between them, with air around: [[a, b]]."""
    runs, n = [], len(words)
    for i in range(n):
        if reason[i] is not None:
            continue
        if runs and runs[-1][1] == i - 1 and words[i][0] - words[i - 1][1] <= pause:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    segments = []
    for first, last in runs:
        lower = min(words[first - 1][1], words[first][0]) if first else 0.0
        upper = max(words[last + 1][0], words[last][1]) if last + 1 < n else duration
        a = max(words[first][0] - PAD_BEFORE, lower, 0.0)
        b = min(words[last][1] + PAD_AFTER, upper, duration)
        if b <= a:
            continue
        if segments and a <= segments[-1][1]:
            segments[-1][1] = round(b, 3)
        else:
            segments.append([round(a, 3), round(b, 3)])
    return segments


def _parts(words, reason, group, segments, unheard, duration):
    """The whole girato in order: the kept segments, the removed words (one Part per removal), the sounds with
    no words and the pauses."""
    parts = [Part(a, b, "", NO_WORDS) for a, b in unheard]
    for a, b in segments:
        inside = [w[2] for w, r in zip(words, reason) if r is None and a <= w[0] < b]
        parts.append(Part(a, b, " ".join(inside), KEPT))
    i, n = 0, len(words)
    while i < n:
        if reason[i] is None:
            i += 1
            continue
        j = i
        while j + 1 < n and reason[j + 1] == reason[i] and group[j + 1] == group[i]:
            j += 1
        parts.append(Part(words[i][0], words[j][1], " ".join(w[2] for w in words[i:j + 1]), reason[i]))
        i = j + 1
    covered, t = sorted((p.start, p.end) for p in parts), 0.0
    for a, b in covered + [(duration, duration)]:
        if a - t > 0.05:
            parts.append(Part(round(t, 3), round(a, 3), "", PAUSED))
        t = max(t, b)
    return sorted(parts, key=lambda p: (p.start, p.end))


def _notes(words, keep, content, unheard):
    notes = [f"{a:.2f} s: {b - a:.1f} s di {NO_WORDS}, tolto: se è una frase che la trascrizione non ha scritto, "
             "rimettilo nei segmenti" for a, b in unheard]
    for w, k in zip(words, keep):
        if not k:
            continue
        if w[1] - w[0] > LONG_WORD:
            notes.append(f"{w[0]:.2f} s: «{w[2]}» dura {w[1] - w[0]:.1f} s: forse dentro c'è parlato che la "
                         "trascrizione non ha scritto (una ripartenza?): ascoltalo")
        elif w[1] - w[0] < 0.01:
            notes.append(f"{w[0]:.2f} s: «{w[2]}» non ha durata: forse la trascrizione l'ha inventata")
    for s, _ in _sentences(words, [i for i in content if keep[i]]):
        if _stumbles(words[s[-1]][2]):
            notes.append(f"{words[s[0]][0]:.2f} s: «{_text(words, s)}» è interrotta e resta nel "
                         "taglio: guardala")
    return notes


def cut_words(words, duration, fillers=False, pause=PAUSE, unheard=()):
    """The Taglio of a girato `duration` seconds long from its Trascrizione `words` ([[start, end, text]]);
    `unheard` are the stretches with sound but no words ([[start, end]], content_engine.transcript)."""
    words = sorted(([float(a), float(b), str(t).strip()] for a, b, t in words if str(t).strip()),
                   key=lambda w: w[0])
    if not words:
        raise FootageError("nel girato non c'è parlato: la trascrizione non ha trovato parole")
    n = len(words)
    norms = [_norm(w[2]) for w in words]
    reason, group = [None] * n, [None] * n
    if fillers:
        for i, w in enumerate(norms):
            if w in FILLERS:
                reason[i], group[i] = FILLER, ("intercalare", i)
    content = [i for i in range(n) if reason[i] is None and norms[i] and norms[i] not in FILLERS]
    removal = 0
    while (hit := _restart(words, [norms[i] for i in content], content)) is not None:
        removal += 1
        for i in range(content[hit[0]], content[hit[1]]):
            if reason[i] is None:
                reason[i], group[i] = RESTART, removal
        content = [i for i in content if reason[i] is None]
    for first, last in _halfway(words, norms, content):
        removal += 1
        for i in range(first, last + 1):
            if reason[i] is None:
                reason[i], group[i] = HALFWAY, removal
    keep = [r is None for r in reason]
    segments = _segments(words, reason, pause, duration)
    unheard = [[float(a), float(b)] for a, b in unheard]
    kept = [i for i in content if keep[i]]
    return Cut(words, keep, segments, _parts(words, reason, group, segments, unheard, duration),
               _notes(words, keep, content, unheard) + _alike_sentences(words, norms, kept), duration)


def markdown(cut, meta):
    """TAGLIO.md: the girato in order, what is kept and what goes with its times, and the proposed segments.
    `meta`: id, files (names, in order), copy (the girato the engine works on), language, fillers, recipe,
    notices."""
    removed = cut.removed
    tally = {}
    for p in removed:
        tally[p.reason] = tally.get(p.reason, 0) + 1
    what = ", ".join(count(k, reason, PLURALS[reason]) for reason, k in tally.items()) or "niente"
    files = meta["files"]
    lines = [f"# Taglio · {meta['id']}", "",
             f"- Girato: {count(len(files), 'file', 'file')} in ordine ({', '.join(files)}) → `{meta['copy']}` "
             f"({cut.duration:.1f} s)",
             f"- Dopo il taglio: {cut.kept_secs:.1f} s in {count(len(cut.segments), 'segmento', 'segmenti')}; "
             f"tolti {cut.duration - cut.kept_secs:.1f} s ({what})",
             f"- Lingua: {meta['language'] or 'rilevata'} · trascrizione parola per parola, con esitazioni e "
             "ripartenze: `trascrizione.json`",
             f"- Pause oltre {PAUSE:.2f} s tagliate · intercalari: "
             + ("tolti" if meta["fillers"] else "tenuti (per toglierli: --intercalari)"),
             f"- Ricetta proposta: `{meta['recipe']}`. Scrivi l'hook, correggi i segmenti se serve, poi "
             "`scelta.json` come dice CLAUDE.md, e rilancia.", ""]
    for note in meta.get("notices", []):
        lines += [f"> attenzione: {note}", ""]
    if cut.notes:
        lines += ["## Da guardare", ""] + [f"- {n}" for n in cut.notes] + [""]
    lines += ["## Il girato, nell'ordine", ""]
    for p in cut.parts:
        span = f"{p.start:.2f}–{p.end:.2f}"
        if p.reason == KEPT:
            lines.append(f"- {span} · tenuta: «{p.text}»")
        elif p.reason == PAUSED:
            lines.append(f"- {span} · pausa tolta ({p.end - p.start:.1f} s)")
        elif p.reason == NO_WORDS:
            lines.append(f"- {span} · {NO_WORDS}, tolto ({p.end - p.start:.1f} s)")
        else:
            lines.append(f"- {span} · tolta, {p.reason}: «{p.text}»")
    lines += ["", "## Segmenti della Ricetta proposta", ""]
    lines += [f"{k}. {a:.2f} → {b:.2f} ({b - a:.1f} s)" for k, (a, b) in enumerate(cut.segments, 1)]
    return "\n".join(lines) + "\n"
