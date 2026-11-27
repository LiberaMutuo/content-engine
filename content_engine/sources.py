"""Fonti: every adapter turns a reference written in the Ricetta (a path or a link) into a Sorgente (`Source`).

A Source gives:
- `streams()`: the video and audio durations of the whole timeline (for a link: without downloading it, if
  the light copy is not there yet);
- `path`: a local file with the whole timeline, to transcribe and preview (for a link: the light copy, low
  picture and full audio, downloaded on first use);
- `clip_input(a, b)`: a local file holding the seconds a..b in the best quality, and the Sorgente time of its
  first second; the render cuts from there. `prepare(segments)` fetches them in as few downloads as possible.
- `blocky_spans(start, end)`: the stretches whose HD picture is blocks because the streamer's upload
  collapsed, for the Sorgenti that can be measured (Twitch lives); None for the others. See docs/adr/0004.
For a file all of these are the file itself. YouTube (ticket 05) and Twitch (ticket 06) download only the
chosen seconds in HD. See docs/adr/0003."""
import concurrent.futures
import http.client
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid
from pathlib import Path

from content_engine import quality
from content_engine.errors import SourceError
from content_engine.ids import slug
from content_engine.media import Streams, streams

DEFAULT_MARGIN = 2.0            # seconds fetched around each Segmento, so a small trim needs no new download
MAX_MARGIN = 30.0
JOIN_GAP = 5.0                  # Segmenti closer than this are fetched in one download
LIGHT_TIMEOUT = 3 * 3600        # a light copy of a long live takes minutes; hours means something is stuck
SECTION_TIMEOUT = 20 * 60
WAY_OUT = "Scarica il video dal tuo PC (o fattelo mandare dal cliente) e passalo come file."
NOT_MEASURED = "qualità HD non misurata"
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)


def check_margin(margin):
    if not isinstance(margin, (int, float)) or math.isnan(margin) or not 0 <= margin <= MAX_MARGIN:
        raise SourceError(f"margine non valido: {margin!r} (da 0 a {MAX_MARGIN:.0f} secondi)")
    return float(margin)


def run_ytdlp(args, timeout=None):
    """The one place that runs yt-dlp (tests replace it with a fake). The Python module, not a program on PATH."""
    return subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-playlist", *args],
                          capture_output=True, text=True, timeout=timeout)


def fetch_text(url):
    """A small text file from the web (an HLS playlist). With fetch_size and fetch_file, the only network access
    besides yt-dlp; tests replace all of them."""
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def fetch_size(url):
    """The size in bytes of a file on the web, without downloading it (HEAD). ValueError without a size."""
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
        length = r.headers.get("Content-Length")
    if length is None:
        raise ValueError(f"nessuna dimensione per {url}")
    return int(length)


def fetch_file(url, path):
    """Download a file from the web to `path`. ValueError when fewer bytes arrive than the server announced."""
    with urllib.request.urlopen(url, timeout=60) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)
        expected, got = r.headers.get("Content-Length"), f.tell()
    if expected is not None and got != int(expected):
        raise ValueError(f"download incompleto: {got} byte su {expected}")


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

    def blocky_spans(self, start=0.0, end=None, precise=False):
        """quality.Span list where the HD picture is blocks (or could not be measured), overlapping start..end;
        None when this Sorgente cannot be measured that way (files, YouTube). See content_engine.quality."""
        return None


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
    DOWNLOAD_ARGS = ()                  # extra yt-dlp options for every download
    ERRORS = ()                         # (lowercase text in yt-dlp's output, message for Bogdan)
    label = "il sito"

    def __init__(self, name, margin=DEFAULT_MARGIN, root=Path("work") / "sources"):
        self.name, self.margin = name, check_margin(margin)
        self.folder = Path(root) / name

    @property
    def default_id(self):
        return self.name

    def _reason(self, output, what):
        """What went wrong, from yt-dlp's output, in one plain Italian sentence without the final period."""
        low = (output or "").lower()
        if "does not pass filter" in low and "is_live" in low:
            return "è una live ancora in onda: riprova quando è finita"
        for needle, message in self.ERRORS:
            if needle in low:
                return message.rstrip(".")
        last = next((l for l in reversed((output or "").strip().splitlines()) if l.strip()), "nessun dettaglio")
        return f"{self.label} non ha dato {what}: {last[:200].rstrip('.')}"

    def _explain(self, output, what):
        return f"{self._reason(output, what)}. {WAY_OUT}"

    def _download(self, target, args, what, timeout):
        if target.is_file():
            return target.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f"{target.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part.mp4")   # one per download
        try:
            r = run_ytdlp([*self.DOWNLOAD_ARGS, *args, "--match-filter", "!is_live", "--merge-output-format", "mp4",
                           "-o", str(part), self.ref], timeout=timeout)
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


class TwitchSource(DownloadedSource):
    """A whole live (VOD) on Twitch: the 160p rendition to choose, the 1080p one for the Clips, and a map of
    the 1080p bitrate read from the sizes of its ~10 s HLS chunks, without downloading them (ADR 0004)."""
    label = "Twitch"
    LIGHT_FORMAT = "160p/worst"
    HD_FORMAT = "1080p60/1080p/b[height<=1080]/b"
    DOWNLOAD_ARGS = ("-N", "8")         # a live is hundreds of chunks: fetch 8 at a time
    ERRORS = (
        ("subscriber-only", "il VOD è solo per gli abbonati del canale."),
        ("does not exist", "il VOD Twitch non esiste (numero sbagliato, oppure Twitch l'ha già cancellato: tiene "
                           "le live 7-60 giorni)."),
        ("too many requests", "Twitch ora non risponde (troppe richieste): riprova più tardi."),
    )

    def __init__(self, vod_id, margin=DEFAULT_MARGIN, root=Path("work") / "sources"):
        super().__init__(f"twitch-{vod_id}", margin=margin, root=root)
        self.vod_id = vod_id
        self.ref = f"https://www.twitch.tv/videos/{vod_id}"

    def _ask(self, args, what):
        """yt-dlp's JSON answer about `what`, or a SourceError in plain Italian."""
        try:
            r = run_ytdlp(args, timeout=120)
        except subprocess.TimeoutExpired:
            raise SourceError(f"Twitch non risponde. {WAY_OUT}")
        if r.returncode != 0:
            raise SourceError(self._explain(f"{r.stdout}\n{r.stderr}", what))
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            raise SourceError(f"Twitch ha dato {what} in un formato che non capisco. {WAY_OUT}")

    def _check_whole_live(self):
        """Only whole lives: the VOD must be among the channel's past broadcasts (Twitch "archives"), not a
        highlight or an upload. Checked once, before the first download, and remembered."""
        mark = self.folder / "live_intera.json"
        if mark.is_file():
            return
        login = (self._ask(["-J", "--skip-download", self.ref], "le informazioni della live") or {}).get("uploader_id")
        listing = self._ask(["--flat-playlist", "-J", f"https://www.twitch.tv/{login}/videos?filter=archives&sort=time"],
                            "l'elenco delle live del canale") if login else {}
        ids = {str(e.get("id", "")).lstrip("v") for e in (listing or {}).get("entries") or []}
        if self.vod_id not in ids:
            raise SourceError(f"il video Twitch {self.vod_id} non è una live intera del canale {login or '?'}: è un "
                              "momento salvato (highlight) o un video caricato. Si usano solo live intere: dal canale, "
                              "Video → Trasmissioni passate.")
        self.folder.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps({"channel": login}), encoding="utf-8")

    def _download(self, target, args, what, timeout):
        if not target.is_file():
            self._check_whole_live()
        return super()._download(target, args, what, timeout)

    def _chunks(self):
        """The 1080p chunks of the live (quality.Chunk), from quality.json when they are already known."""
        try:
            data = json.loads(self._quality_file.read_text(encoding="utf-8"))
            if data.get("format") == self.HD_FORMAT:
                return [quality.Chunk(**c) for c in data["chunks"]]
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            pass
        try:
            r = run_ytdlp(["-g", "-f", self.HD_FORMAT, "--match-filter", "!is_live", self.ref], timeout=120)
        except subprocess.TimeoutExpired:
            raise SourceError(f"{NOT_MEASURED}: Twitch non risponde")
        url = next((line.strip() for line in r.stdout.splitlines() if line.strip()), "")
        if r.returncode != 0:
            why = self._reason(f"{r.stdout}\n{r.stderr}", "l'indirizzo della live in HD")
            raise SourceError(f"{NOT_MEASURED}: {why}")
        if not url:
            raise SourceError(f"{NOT_MEASURED}: Twitch non dà l'indirizzo della live in HD (è ancora in onda?)")
        try:
            text = fetch_text(url)
        except NETWORK_ERRORS as e:
            raise SourceError(f"{NOT_MEASURED}: Twitch non dà l'elenco dei pezzi della live ({e})")
        try:
            chunks = quality.parse_playlist(text, url)
        except ValueError as e:
            raise SourceError(f"{NOT_MEASURED}: l'elenco dei pezzi della live non si legge ({e})")
        if not chunks:
            raise SourceError(f"{NOT_MEASURED}: l'elenco dei pezzi della live è vuoto")
        return chunks

    @property
    def _quality_file(self):
        return self.folder / "quality.json"

    def _save(self, chunks):
        """Keep the measured sizes, also those another run measured meanwhile (no update is lost)."""
        try:
            known = {c["url"]: c["size"] for c in json.loads(self._quality_file.read_text(encoding="utf-8"))["chunks"]}
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            known = {}
        for c in chunks:
            c.size = c.size if c.size is not None else known.get(c.url)
        self.folder.mkdir(parents=True, exist_ok=True)
        part = self._quality_file.with_name(f"quality.{os.getpid()}-{uuid.uuid4().hex[:8]}.part")
        part.write_text(json.dumps({"format": self.HD_FORMAT, "chunks": [c.to_json() for c in chunks]}),
                        encoding="utf-8")
        part.replace(self._quality_file)

    def _chunk_file(self, chunk):
        return self.folder / "chunks" / f"{chunk.start:011.3f}.ts"

    def _second_by_second(self, chunk):
        """The low seconds of one chunk, from the original file (downloaded whole, once, into chunks/); None
        when it cannot be downloaded or read."""
        target = self._chunk_file(chunk)
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f"{target.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part")
            try:
                fetch_file(chunk.url, part)
                part.replace(target)
            except NETWORK_ERRORS:
                part.unlink(missing_ok=True)
                return None
        found = quality.packets(target)
        if not found:                       # unreadable: download it again next time
            target.unlink(missing_ok=True)
            return None
        return quality.low_seconds(chunk, found)

    def blocky_spans(self, start=0.0, end=None, precise=False):
        """Stretches overlapping start..end: blocks (Mbps under quality.LOW_MBPS) or not measured (mbps None).
        The map weighs each chunk once (kept in quality.json). `precise` also reads the chunks second by
        second, as the render does for its Segmenti."""
        self._check_whole_live()
        end = math.inf if end is None else end
        chunks = self._chunks()
        wanted = [c for c in chunks if c.overlaps(start, end)]
        missing = [c for c in wanted if c.size is None]
        if missing:
            with concurrent.futures.ThreadPoolExecutor(16) as pool:
                for chunk, size in zip(missing, pool.map(_size_or_none, [c.url for c in missing])):
                    chunk.size = size
        seconds = []
        if precise:                         # a low second grows WIDEN into the chunks around it: read those too
            for chunk in (c for c in chunks if c.overlaps(start - quality.WIDEN, end + quality.WIDEN)):
                low = self._second_by_second(chunk)
                if low is None and chunk.overlaps(start, end):
                    seconds.append(quality.Span(chunk.start, chunk.start + chunk.length, None))
                seconds += [s for s in low or [] if quality.overlaps(s.start, s.end, start, end)]
            for chunk in missing:           # its weight did not answer, but the chunk itself came: weigh that
                if chunk.size is None and self._chunk_file(chunk).is_file():
                    chunk.size = self._chunk_file(chunk).stat().st_size
        if missing or precise or not self._quality_file.is_file():
            self._save(chunks)
        return quality.merge(quality.map_spans(wanted, start, end) + seconds)


def _size_or_none(url):
    """A chunk's bytes, asked twice before giving up."""
    for _ in range(2):
        try:
            return fetch_size(url)
        except NETWORK_ERRORS:
            continue
    return None


_YOUTUBE_HOST = r"(?:(?:www\.|m\.|music\.)?youtube\.com|youtu\.be)"
_YOUTUBE = re.compile(rf"^(?i:https?://)?(?i:{_YOUTUBE_HOST})/"
                      r"(?:(?i:watch)\?(?:[^#]*&)?v=|(?i:shorts|live|embed)/)?([A-Za-z0-9_-]{11})(?=$|[?&#/])")
_YOUTUBE_PLAYLIST = re.compile(rf"^(?:https?://)?{_YOUTUBE_HOST}/playlist\?", re.I)
_TWITCH_HOST = r"(?:(?:www|go|m|clips|player)\.)?twitch\.tv"
_TWITCH_VOD = re.compile(r"^(?:https?://)?(?:"
                         r"(?:(?:www|go|m)\.)?twitch\.tv/(?:videos|[^/?#]+/v(?:ideo)?)/"
                         r"|player\.twitch\.tv/\?(?:[^#]*&)?video=v?"
                         r"|(?:(?:www|go|m)\.)?twitch\.tv/[^/?#]+/schedule\?(?:[^#]*&)?vodID="
                         r")(\d+)(?=$|[?&#/])", re.I)
_TWITCH_CLIP = re.compile(rf"^(?:https?://)?(?:clips\.twitch\.tv/|{_TWITCH_HOST}/(?:[^/?#]+/)?clips?(?:$|[/?#])"
                          rf"|{_TWITCH_HOST}/[^?#]*[?&]filter=clips)", re.I)
_TWITCH_ID = re.compile(r"^v?(\d{6,12})$", re.I)
_LOOKS_LIKE_LINK = re.compile(rf"^(?:[a-z][a-z0-9+.-]*://|{_YOUTUBE_HOST}/|{_TWITCH_HOST}(?:$|/))", re.I)


def open_source(ref, base_dir, margin=DEFAULT_MARGIN):
    """The Sorgente for `ref`: a YouTube link, a Twitch VOD (link or number), or a file path (absolute, or
    relative to `base_dir`; a file wins over a VOD number)."""
    ref = str(ref).strip()
    check_margin(margin)
    if _LOOKS_LIKE_LINK.match(ref):
        if _YOUTUBE_PLAYLIST.match(ref):
            raise SourceError("le playlist non vanno: passa il link di un singolo video.")
        m = _YOUTUBE.match(ref)
        if m:
            return YouTubeSource(m.group(1), margin=margin)
        m = _TWITCH_VOD.match(ref)
        if m:
            return TwitchSource(m.group(1), margin=margin)
        if _TWITCH_CLIP.match(ref):
            raise SourceError("le clip di Twitch non si usano: solo live intere, tagliate da noi. Passa il link "
                              "della live (twitch.tv/videos/<numero>) da cui viene la clip.")
        if re.match(rf"^(?:https?://)?{_TWITCH_HOST}(?:$|/)", ref, re.I):
            raise SourceError("di Twitch serve il link di una live finita: twitch.tv/videos/<numero> (dal canale: "
                              "Video → Trasmissioni passate).")
        raise SourceError(f"link non supportato o non valido: {ref}. I link vanno da YouTube e dalle live di "
                          "Twitch; per il resto passa il video come file.")
    path = (Path(base_dir) / ref).resolve()
    if path.is_file():
        return FileSource(path)
    m = _TWITCH_ID.match(ref)
    if m:
        return TwitchSource(m.group(1), margin=margin)
    raise SourceError(f"sorgente non trovato: {path}")
