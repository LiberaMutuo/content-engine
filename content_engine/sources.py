"""Fonti: every adapter turns a reference written in the Ricetta into a Sorgente, a local video file.
Only the `file` Fonte exists for now; YouTube and Twitch plug in here (tickets 05 and 06)."""
import re
from pathlib import Path

from content_engine.errors import SourceError

_URL = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def source_file(ref, base_dir):
    """The Sorgente for `ref`: a path relative to `base_dir` (the Ricetta's folder) or absolute."""
    if _URL.match(str(ref)):
        raise SourceError(f"per ora il motore lavora solo su file locali, non su link: {ref}")
    path = (Path(base_dir) / ref).resolve()
    if not path.is_file():
        raise SourceError(f"sorgente non trovato: {path}")
    return path
