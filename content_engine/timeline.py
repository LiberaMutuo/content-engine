"""The Clip's timeline: the Segmenti of a Ricetta cut from the Sorgente, joined in order, some of them sped up.
Maps Sorgente seconds (beats, words) to Clip seconds. Adapted from wastedclips-studio (studio.py: remap)."""
from dataclasses import dataclass

from content_engine.errors import RecipeError

MIN_SPEED, MAX_SPEED = 1.0, 1.6        # above 1.6 a voice sounds fake


@dataclass(frozen=True)
class Piece:
    start: float        # Sorgente seconds
    end: float
    speed: float
    at: float           # where it starts in the Clip

    @property
    def length(self):
        return (self.end - self.start) / self.speed


def _speed(segment):
    if len(segment) < 3:
        return 1.0
    s = segment[2]
    if isinstance(s, bool) or not isinstance(s, (int, float)) or not MIN_SPEED <= s <= MAX_SPEED:
        raise RecipeError(f"velocità non valida nel segmento {segment!r}: va da 1,0 a 1,6 "
                          "(la terza cifra accelera i tratti senza parlato; sopra 1,6 la voce suona falsa)")
    return float(s)


class Timeline:
    def __init__(self, segments):
        self.pieces, t = [], 0.0
        for seg in segments:
            p = Piece(float(seg[0]), float(seg[1]), _speed(seg), t)
            self.pieces.append(p)
            t += p.length
        self.duration = t

    @property
    def segments(self):
        """[(start, end)] in Sorgente seconds, without the speeds."""
        return [(p.start, p.end) for p in self.pieces]

    @property
    def cuts(self):
        """Clip seconds where a new Segmento starts (not the first)."""
        return [round(p.at, 3) for p in self.pieces[1:]]

    def to_clip(self, t):
        """Every Clip second that shows Sorgente second `t` (none, one, or more when Segmenti repeat). The very
        end of a Segmento is not shown: a beat there would fall after the last frame or on the next cut."""
        return [p.at + (t - p.start) / p.speed for p in self.pieces if p.start <= t < p.end]

    def from_unsped(self, t):
        """A second of the Segmenti joined at normal speed (as face detection reads them) in the Clip."""
        u = 0.0
        for p in self.pieces:
            plain = p.end - p.start
            if t < u + plain or p is self.pieces[-1]:
                return p.at + (t - u) / p.speed
            u += plain
        return t

    def span_to_clip(self, a, b):
        """The Clip stretches that show Sorgente seconds a..b."""
        out = []
        for p in self.pieces:
            lo, hi = max(a, p.start), min(b, p.end)
            if hi > lo:
                out.append((p.at + (lo - p.start) / p.speed, p.at + (hi - p.start) / p.speed))
        return out

    def words(self, words, min_inside=0.5):
        """Trascrizione words [start, end, text] in Clip seconds. A word enters a Segmento when at least
        `min_inside` of it falls inside; a word cut exactly in half between two Segmenti that follow each other
        in the Sorgente goes to the first one only. It is clamped to its Segmento."""
        out = []
        for i, p in enumerate(self.pieces):
            prev = self.pieces[i - 1] if i else None
            follows = prev is not None and abs(prev.end - p.start) < 1e-9
            for s, e, text in words:
                inside, length = min(e, p.end) - max(s, p.start), e - s
                half = length > 0 and abs(inside - min_inside * length) < 1e-9
                taken_before = half and s < p.start and follows and prev.start <= s
                if (length <= 0 and p.start <= s <= p.end) or (length > 0 and inside >= min_inside * length
                                                                  and not taken_before):
                    out.append([round(p.at + (max(s, p.start) - p.start) / p.speed, 3),
                                round(p.at + (min(e, p.end) - p.start) / p.speed, 3), text])
        return out
