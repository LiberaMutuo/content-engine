"""Tratti a quadretti (ADR 0004): where a live's HD picture is blocks because the streamer's upload collapsed.

Two measures, both on the original 1080p HLS chunks of the live (~10 s each), never on our re-encoded sections:
- the map: bytes of every chunk (one HEAD each), for the whole live in seconds, for the Shortlist;
- the check: the chunks under a Ricetta's Segmenti, downloaded and read second by second (as hd_fetch.py of the
  Studio did), for the render, so a short collapse inside a good chunk is caught too.
Pure functions here; the network is in content_engine.sources."""
import math
import subprocess
from dataclasses import asdict, dataclass
from typing import NamedTuple
from urllib.parse import urljoin

from content_engine.moments import mmss

LOW_MBPS = 1.6       # under this the 1080p picture is blocks: no filter saves it (the Studio's threshold)
WIDEN = 1.0          # second by second: packet times run ~1 s ahead of the frames, so each low second grows 1 s
GUARD = 0.5          # the render checks every Segmento this much wider: the 160p timeline and the playlist may differ


class Span(NamedTuple):
    start: float
    end: float
    mbps: float | None       # the lowest Mbps in the stretch; None: it could not be measured


@dataclass
class Chunk:
    start: float
    length: float
    url: str
    size: int | None = None  # bytes, once measured

    def overlaps(self, start, end):
        return overlaps(self.start, self.start + self.length, start, end)

    def to_json(self):
        return asdict(self)


def overlaps(a0, a1, b0, b1):
    """True when a0..a1 and b0..b1 share some time (touching ends do not count)."""
    return a0 < b1 and a1 > b0


def parse_playlist(text, url):
    """The chunks of an HLS media playlist, with their start in the live; chunk names are resolved against the
    playlist's address. Zero-length chunks are skipped. A malformed duration raises ValueError."""
    chunks, t, length = [], 0.0, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            try:
                length = float(line[8:].split(",")[0])
            except ValueError:
                length = math.nan
            if not math.isfinite(length) or length < 0:
                raise ValueError(f"durata non valida: {line}")
        elif line and not line.startswith("#") and length is not None:
            if length > 0:
                chunks.append(Chunk(round(t, 3), length, urljoin(url, line)))
            t, length = t + length, None
    return chunks


def merge(spans):
    """Touching stretches of the same kind (blocks, or not measured) become one, keeping the lowest Mbps."""
    out = []
    for s in sorted(spans, key=lambda s: (s.start, s.end, s.mbps is None, s.mbps or 0.0)):
        last = out[-1] if out else None
        if last and (last.mbps is None) == (s.mbps is None) and s.start <= last.end + 0.01:
            low = None if s.mbps is None else min(last.mbps, s.mbps)
            out[-1] = Span(last.start, max(last.end, s.end), low)
        else:
            out.append(s)
    return [Span(round(s.start, 3), round(s.end, 3), None if s.mbps is None else round(s.mbps, 1)) for s in out]


def map_spans(chunks, start=0.0, end=math.inf):
    """Blocky and unmeasured stretches among the chunks overlapping start..end."""
    out = []
    for c in chunks:
        if not c.overlaps(start, end):
            continue
        if c.size is None:
            out.append(Span(c.start, c.start + c.length, None))
        else:
            mbps = c.size * 8 / 1e6 / c.length
            if mbps < LOW_MBPS:
                out.append(Span(c.start, c.start + c.length, mbps))
    return merge(out)


def packets(path):
    """(pts, bytes) of every video packet of a media file."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,size",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    out = []
    for line in r.stdout.splitlines():
        fields = line.strip().split(",")
        try:
            out.append((float(fields[0]), int(fields[1])))
        except (ValueError, IndexError):
            continue
    return out


def low_seconds(chunk, chunk_packets):
    """The seconds of one chunk under LOW_MBPS, read from its packets, each widened by WIDEN on both sides
    (also into the chunks around it). Every second of the chunk counts: one with no picture is 0 Mbps. A last
    piece of a second shorter than half a second is left to the map."""
    t0 = min((pts for pts, _ in chunk_packets), default=0.0)
    per = {}
    for pts, size in chunk_packets:
        k = int(pts - t0)
        per[k] = per.get(k, 0) + size
    out = []
    for k in range(math.ceil(chunk.length)):
        length = min(1.0, chunk.length - k)
        if length < 0.5:
            continue
        mbps = per.get(k, 0) * 8 / 1e6 / length
        if mbps < LOW_MBPS:
            a = chunk.start + k
            out.append(Span(max(0.0, a - WIDEN), a + length + WIDEN, mbps))
    return merge(out)


def count(n, one, many):
    """"1 tratto", "3 tratti"."""
    return f"{n} {one if n == 1 else many}"


def mbps_text(mbps):
    return f"{mbps:.1f}".replace(".", ",") + " Mbps"


def spans_text(spans):
    """0:20–0:40 (0,9 Mbps), 1:00–1:10 (non misurato)."""
    return ", ".join(f"{mmss(s.start)}–{mmss(s.end)} ({'non misurato' if s.mbps is None else mbps_text(s.mbps)})"
                     for s in spans)


def blocks(spans):
    return [s for s in spans if s.mbps is not None]


def unmeasured(spans):
    return [s for s in spans if s.mbps is None]
