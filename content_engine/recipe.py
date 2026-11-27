"""The Ricetta: one JSON file describing one Clip. Loaded and checked here, with errors in plain Italian."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from content_engine.errors import RecipeError

RIGHTS = ("campagna", "cliente", "proprio")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")


@dataclass
class Recipe:
    id: str
    source: str                 # reference to the Fonte, resolved to a Sorgente by content_engine.sources
    base_dir: Path              # the Ricetta's folder: relative paths start here
    rights: str
    segments: list
    hook: str = ""
    language: str | None = None
    transcript: Path | None = None

    @property
    def duration(self):
        return sum(b - a for a, b in self.segments)


def _check_segment(seg):
    ok = (isinstance(seg, (list, tuple)) and len(seg) == 2
          and all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in seg) and 0 <= seg[0] < seg[1])
    if not ok:
        raise RecipeError(f"segmento non valido: {seg!r} (serve [inizio, fine] in secondi, con inizio < fine)")
    return [float(seg[0]), float(seg[1])]


def load_recipe(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RecipeError(f"ricetta non trovata: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RecipeError(f"la ricetta {path.name} non è un JSON valido: {e}")
    if not isinstance(data, dict):
        raise RecipeError(f"la ricetta {path.name} deve essere un oggetto JSON {{...}}")

    rights = data.get("rights")
    if rights not in RIGHTS:
        raise RecipeError("manca la base dei diritti: nella ricetta \"rights\" deve essere "
                          f"{', '.join(RIGHTS)} (trovato: {rights!r}). Senza diritti il motore non lavora.")
    clip_id = data.get("id")
    if not isinstance(clip_id, str) or not _ID.match(clip_id):
        raise RecipeError(f"\"id\" non valido: {clip_id!r} (solo lettere, numeri, _ e -, senza spazi né /)")
    if not data.get("source"):
        raise RecipeError("nella ricetta manca \"source\" (il file video di partenza)")
    segments = data.get("segments")
    if not isinstance(segments, list) or not segments:
        raise RecipeError("nella ricetta non c'è nessun segmento (\"segments\": [[inizio, fine], ...])")
    hook = data.get("hook", "")
    if not isinstance(hook, str):
        raise RecipeError("\"hook\" deve essere un testo")

    transcript = data.get("transcript")
    return Recipe(id=clip_id, source=str(data["source"]), base_dir=path.parent.resolve(), rights=rights,
                  segments=[_check_segment(s) for s in segments], hook=hook, language=data.get("language"),
                  transcript=(path.parent / transcript).resolve() if transcript else None)
