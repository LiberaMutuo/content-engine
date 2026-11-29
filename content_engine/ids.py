"""Names used as folder and file names: Clip ids, Shortlist ids, cache slugs."""
import re

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")


def is_valid_id(text):
    """Letters, digits, _ and - only: safe as a folder name and inside an ffmpeg filtergraph."""
    return isinstance(text, str) and bool(ID.match(text))


def slug(text, fallback="sorgente"):
    """A valid id made from any text (e.g. a file name)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", text).strip("-_")[:80] or fallback
