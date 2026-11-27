"""Fonti: every adapter turns a reference written in the Ricetta (a path or a link) into a Sorgente.

A Sorgente gives two things:
- `path`: a local file with the whole timeline, used to probe, transcribe and preview (for a link it is a
  light copy: low picture, full audio);
- `clip_input(a, b)`: a local file holding the seconds a..b in the best quality, and the Sorgente time of
  its first second; the render cuts from there.
For a file both are the file itself. YouTube downloads only the chosen seconds in HD (ticket 05);
Twitch plugs in here with ticket 06."""
import re
import subprocess
from pathlib import Path

from content_engine.errors import SourceError

DEFAULT_MARGIN = 2.0            # seconds downloaded around each Segmento, so a small trim needs no new download
LIGHT_FORMAT = "bv*[height<=360]+ba/b[height<=360]/bv*+ba/b"
HD_FORMAT = "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
_URL = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)
_YOUTUBE = re.compile(r"^https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/|embed/)"
                      r"|youtu\.be/)([A-Za-z0-9_-]{11})")
WAY_OUT = "Scarica il video dal tuo PC (o fattelo mandare dal cliente) e passalo come file."
_YOUTUBE_ERRORS = (
    ("private video", "il video YouTube è privato."),
    ("not a bot", "YouTube blocca i download da questo server (controllo anti-bot sui datacenter)."),
    ("confirm your age", "il video YouTube ha un limite di età e chiede l'accesso."),
    ("video unavailable", "il video YouTube non è disponibile (rimosso, o bloccato in questo paese)."),
    ("has been removed", "il video YouTube non è disponibile (rimosso, o bloccato in questo paese)."),
)


def run_ytdlp(args):
    """The one place that runs yt-dlp (tests replace it with a fake)."""
    return subprocess.run(["yt-dlp", "--no-warnings", "--no-playlist", *args], capture_output=True, text=True)


class FileSource:
    """A local video file: it is both the whole timeline and its own HD."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.ref = str(self.path)

    def clip_input(self, a, b):
        return self.path, 0.0


class YouTubeSource:
    """A YouTube video: a light copy for the timeline, HD only for the seconds a Clip uses."""

    def __init__(self, video_id, margin=DEFAULT_MARGIN, root=Path("work") / "sources"):
        self.video_id, self.margin = video_id, margin
        self.ref = f"https://www.youtube.com/watch?v={video_id}"
        self.folder = Path(root) / f"youtube-{video_id}"

    def _download(self, target, args, what):
        if target.is_file():
            return target.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        r = run_ytdlp([*args, "--merge-output-format", "mp4", "-o", str(part), self.ref])
        if r.returncode != 0 or not part.is_file():
            part.unlink(missing_ok=True)
            raise SourceError(self._explain(r.stderr, what))
        part.replace(target)
        return target.resolve()

    @staticmethod
    def _explain(stderr, what):
        low = (stderr or "").lower()
        for needle, message in _YOUTUBE_ERRORS:
            if needle in low:
                return f"{message} {WAY_OUT}"
        last = next((l for l in reversed((stderr or "").strip().splitlines()) if l.strip()), "nessun dettaglio")
        return f"YouTube non ha dato {what}: {last[:200]}. Se succede di nuovo: {WAY_OUT}"

    @property
    def path(self):
        return self._download(self.folder / "light.mp4", ["-f", LIGHT_FORMAT], "la copia leggera del video")

    def clip_input(self, a, b):
        start, end = max(0.0, a - self.margin), b + self.margin
        target = self.folder / f"hd_{start:.2f}_{end:.2f}.mp4"
        part = self._download(target, ["-f", HD_FORMAT, "--download-sections", f"*{start:.2f}-{end:.2f}",
                                       "--force-keyframes-at-cuts"], f"i secondi {start:.0f}-{end:.0f} in HD")
        return part, start


def open_source(ref, base_dir, margin=DEFAULT_MARGIN):
    """The Sorgente for `ref`: a YouTube link, or a file path (absolute, or relative to `base_dir`)."""
    ref = str(ref).strip()
    if _URL.match(ref):
        m = _YOUTUBE.match(ref)
        if m:
            return YouTubeSource(m.group(1), margin=margin)
        raise SourceError(f"link non supportato: {ref}. Per ora i link vanno solo da YouTube "
                          "(Twitch arriva con il ticket 06); per il resto passa il video come file.")
    path = (Path(base_dir) / ref).resolve()
    if not path.is_file():
        raise SourceError(f"sorgente non trovato: {path}")
    return FileSource(path)
