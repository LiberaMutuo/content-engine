"""Fonti: every adapter turns a reference written in the Ricetta (a path or a link) into a Sorgente (`Source`).

A Source gives:
- `streams()`: the video and audio durations of the whole timeline (for a link: without downloading it, if
  the light copy is not there yet);
- `path`: a local file with the whole timeline, to transcribe and preview (for a link: the light copy, low
  picture and full audio, downloaded on first use);
- `clip_input(a, b)`: a local file holding the seconds a..b in the best quality, and the Sorgente time of its
  first second; the render cuts from there. `prepare(segments)` fetches them in as few downloads as possible.
For a file all of these are the file itself. YouTube downloads only the chosen seconds in HD (ticket 05);
Twitch is another DownloadedSource (ticket 06). See docs/adr/0003."""
import json
import math
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from content_engine.errors import SourceError
from content_engine.ids import slug
from content_engine.media import Streams, streams

DEFAULT_MARGIN = 2.0            # seconds fetched around each Segmento, so a small trim needs no new download
MAX_MARGIN = 30.0
JOIN_GAP = 5.0                  # Segmenti closer than this are fetched in one download
LIGHT_TIMEOUT = 3 * 3600        # a light copy of a long live takes minutes; hours means something is stuck
SECTION_TIMEOUT = 20 * 60
WAY_OUT = "Scarica il video dal tuo PC (o fattelo mandare dal cliente) e passalo come file."


def check_margin(margin):
    if not isinstance(margin, (int, float)) or math.isnan(margin) or not 0 <= margin <= MAX_MARGIN:
        raise SourceError(f"margine non valido: {margin!r} (da 0 a {MAX_MARGIN:.0f} secondi)")
    return float(margin)


def run_ytdlp(args, timeout=None):
    """The one place that runs yt-dlp (tests replace it with a fake). The Python module, not a program on PATH."""
    return subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-playlist", *args],
                          capture_output=True, text=True, timeout=timeout)


class Source:
    """A Sorgente. Subclasses set `ref` (what a Ricetta writes as "source") and implement the methods."""
    ref = ""

    @property
    def path(self):
        raise NotImplementedError

    @property
    def default_id(self):
        """The folder name a Shortlist of this Sorgente gets when no --id is given."""
        raise NotImplementedError

    def local_timeline(self):
        """The whole-timeline file if it is already here, else None (never downloads)."""
        return self.path

    def streams(self):
        return streams(self.path)

    def prepare(self, segments):
        """Make every Segmento ready for clip_input (nothing to do for a file)."""

    def clip_input(self, a, b):
        raise NotImplementedError


class FileSource(Source):
    """A local video file: it is both the whole timeline and its own HD."""

    def __init__(self, path):
        self._path = Path(path).resolve()
        self.ref = str(self._path)

    @property
    def path(self):
        return self._path

    @property
    def default_id(self):
        return slug(self._path.stem)

    def clip_input(self, a, b):
        return self._path, 0.0


class DownloadedSource(Source):
    """A Sorgente behind a link: a light copy for the timeline, best-quality sections for the Clips, all
    cached in work/sources/<name>/. Subclasses set `ref`, `label`, the formats and `ERRORS`."""
    LIGHT_FORMAT = "bv*[height<=360]+ba/b[height<=360]/bv*+ba/b"
    HD_FORMAT = "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
    ERRORS = ()                         # (lowercase text in yt-dlp's output, message for Bogdan)
    label = "il sito"

    def __init__(self, name, margin=DEFAULT_MARGIN, root=Path("work") / "sources"):
        self.name, self.margin = name, check_margin(margin)
        self.folder = Path(root) / name

    @property
    def default_id(self):
        return self.name

    def _explain(self, output, what):
        low = (output or "").lower()
        if "does not pass filter" in low and "is_live" in low:
            return f"è una live ancora in onda: riprova quando è finita. Oppure: {WAY_OUT}"
        for needle, message in self.ERRORS:
            if needle in low:
                return f"{message} {WAY_OUT}"
        last = next((l for l in reversed((output or "").strip().splitlines()) if l.strip()), "nessun dettaglio")
        return f"{self.label} non ha dato {what}: {last[:200]}. Se succede di nuovo: {WAY_OUT}"

    def _download(self, target, args, what, timeout):
        if target.is_file():
            return target.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f"{target.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part.mp4")   # one per download
        try:
            r = run_ytdlp([*args, "--match-filter", "!is_live", "--merge-output-format", "mp4", "-o", str(part),
                           self.ref], timeout=timeout)
        except subprocess.TimeoutExpired:
            part.unlink(missing_ok=True)
            raise SourceError(f"download di {what} troppo lungo (oltre {timeout // 60} minuti), fermato. {WAY_OUT}")
        if r.returncode != 0 or not part.is_file():
            part.unlink(missing_ok=True)
            raise SourceError(self._explain(f"{r.stdout}\n{r.stderr}", what))
        part.replace(target)
        return target.resolve()

    @property
    def path(self):
        return self._download(self.folder / "light.mp4", ["-f", self.LIGHT_FORMAT], "la copia leggera del video",
                              LIGHT_TIMEOUT)

    def local_timeline(self):
        light = self.folder / "light.mp4"
        return light.resolve() if light.is_file() else None

    def streams(self):
        """From the light copy when it is there, otherwise from the link's metadata (nothing downloaded)."""
        light = self.folder / "light.mp4"
        if light.is_file():
            return streams(light)
        try:
            r = run_ytdlp(["-J", "--skip-download", self.ref], timeout=120)
        except subprocess.TimeoutExpired:
            raise SourceError(f"{self.label} non risponde. {WAY_OUT}")
        if r.returncode != 0:
            raise SourceError(self._explain(f"{r.stdout}\n{r.stderr}", "le informazioni del video"))
        try:
            duration = float(json.loads(r.stdout)["duration"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            raise SourceError(f"{self.label} non dice quanto dura il video (è una live in corso?). {WAY_OUT}")
        return Streams(video=duration, audio=duration)

    def _sections(self):
        """Cached sections: [(start, end, path)], from their names hd_<start>_<end>.mp4."""
        out = []
        for p in self.folder.glob("hd_*.mp4"):
            m = re.fullmatch(r"hd_(\d+\.\d\d)_(\d+\.\d\d)", p.stem)
            if m:
                out.append((float(m.group(1)), float(m.group(2)), p.resolve()))
        return out

    def _fetch(self, start, end):
        start, end = round(max(0.0, start), 2), round(end, 2)
        target = self.folder / f"hd_{start:.2f}_{end:.2f}.mp4"
        self._download(target, ["-f", self.HD_FORMAT, "--download-sections", f"*{start:.2f}-{end:.2f}",
                                "--force-keyframes-at-cuts"], f"i secondi {start:.0f}-{end:.0f} in HD",
                       SECTION_TIMEOUT)
        return target.resolve(), start

    def prepare(self, segments):
        """Fetch the Segmenti (with their margin) in as few sections as possible: close ones go together."""
        spans = sorted((max(0.0, a - self.margin), b + self.margin) for a, b in segments)
        merged = []
        for a, b in spans:
            if merged and a - merged[-1][1] <= JOIN_GAP:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        for a, b in merged:
            if not any(s <= a and e >= b for s, e, _ in self._sections()):
                self._fetch(a, b)

    def clip_input(self, a, b):
        """A cached section that holds a..b (any earlier download that covers it), else a new one."""
        for s, e, path in sorted(self._sections(), key=lambda x: x[1] - x[0]):
            if s <= a and e >= b:
                return path, s
        return self._fetch(a - self.margin, b + self.margin)


class YouTubeSource(DownloadedSource):
    label = "YouTube"
    ERRORS = (
        ("try again later", "YouTube ora non risponde (troppe richieste): riprova più tardi."),
        ("private video", "il video YouTube è privato."),
        ("not a bot", "YouTube blocca i download da questo server (controllo anti-bot sui datacenter)."),
        ("confirm your age", "il video YouTube ha un limite di età e chiede l'accesso."),
        ("video unavailable", "il video YouTube non è disponibile (rimosso, o bloccato in questo paese)."),
        ("has been removed", "il video YouTube non è disponibile (rimosso, o bloccato in questo paese)."),
    )

    def __init__(self, video_id, margin=DEFAULT_MARGIN, root=Path("work") / "sources"):
        super().__init__(f"youtube-{video_id}", margin=margin, root=root)
        self.video_id = video_id
        self.ref = f"https://www.youtube.com/watch?v={video_id}"


_YOUTUBE_HOST = r"(?:(?:www\.|m\.|music\.)?youtube\.com|youtu\.be)"
_YOUTUBE = re.compile(rf"^(?i:https?://)?(?i:{_YOUTUBE_HOST})/"
                      r"(?:(?i:watch)\?(?:[^#]*&)?v=|(?i:shorts|live|embed)/)?([A-Za-z0-9_-]{11})(?=$|[?&#/])")
_YOUTUBE_PLAYLIST = re.compile(rf"^(?:https?://)?{_YOUTUBE_HOST}/playlist\?", re.I)
_LOOKS_LIKE_LINK = re.compile(rf"^(?:[a-z][a-z0-9+.-]*://|{_YOUTUBE_HOST}/)", re.I)


def open_source(ref, base_dir, margin=DEFAULT_MARGIN):
    """The Sorgente for `ref`: a YouTube link, or a file path (absolute, or relative to `base_dir`)."""
    ref = str(ref).strip()
    check_margin(margin)
    if _LOOKS_LIKE_LINK.match(ref):
        if _YOUTUBE_PLAYLIST.match(ref):
            raise SourceError("le playlist non vanno: passa il link di un singolo video.")
        m = _YOUTUBE.match(ref)
        if m:
            return YouTubeSource(m.group(1), margin=margin)
        raise SourceError(f"link non supportato o non valido: {ref}. Per ora i link vanno solo da YouTube "
                          "(Twitch arriva con il ticket 06); per il resto passa il video come file.")
    path = (Path(base_dir) / ref).resolve()
    if not path.is_file():
        raise SourceError(f"sorgente non trovato: {path}")
    return FileSource(path)
