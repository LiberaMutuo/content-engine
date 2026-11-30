"""Names used as folder and file names: Clip ids, Shortlist ids, cache slugs."""
import re

MAX_ID = 80
ID = re.compile(rf"^[A-Za-z0-9][A-Za-z0-9_-]{{0,{MAX_ID - 1}}}$")


def is_valid_id(text):
    """Letters, digits, _ and - only: safe as a folder name and inside an ffmpeg filtergraph."""
    return isinstance(text, str) and bool(ID.match(text))


def slug(text, fallback="sorgente"):
    """A valid id made from any text (e.g. a file name)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-_")[:MAX_ID] or fallback
