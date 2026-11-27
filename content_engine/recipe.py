"""The Ricetta: one JSON file describing one Clip. Loaded and checked here, with errors in plain Italian."""
import json
from dataclasses import dataclass
from pathlib import Path

RIGHTS = ("campagna", "cliente", "proprio")


class RecipeError(ValueError):
    """A Ricetta that cannot be used; the message is meant for Bogdan."""


@dataclass
class Recipe:
    id: str
    source: Path
    rights: str
    segments: list
    hook: str = ""
    language: str | None = None
    words: Path | None = None

    @property
    def duration(self):
        return sum(b - a for a, b in self.segments)


def load_recipe(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RecipeError(f"ricetta non trovata: {path}")
    except json.JSONDecodeError as e:
        raise RecipeError(f"la ricetta {path.name} non è un JSON valido: {e}")
    base = path.parent

    rights = data.get("rights")
    if rights not in RIGHTS:
        raise RecipeError("manca la base dei diritti: nella ricetta \"rights\" deve essere "
                          f"{', '.join(RIGHTS)} (trovato: {rights!r}). Senza diritti il motore non lavora.")
    for key in ("id", "source"):
        if not data.get(key):
            raise RecipeError(f"nella ricetta manca \"{key}\"")
    source = (base / data["source"]).resolve()
    if not source.is_file():
        raise RecipeError(f"sorgente non trovato: {source}")

    segments = data.get("segments") or []
    if not segments:
        raise RecipeError("nella ricetta non c'è nessun segmento (\"segments\")")
    for seg in segments:
        if len(seg) != 2 or not all(isinstance(t, (int, float)) for t in seg) or not 0 <= seg[0] < seg[1]:
            raise RecipeError(f"segmento non valido: {seg} (serve [inizio, fine] in secondi, con inizio < fine)")

    words = data.get("words")
    return Recipe(id=str(data["id"]), source=source, rights=rights, segments=[[float(a), float(b)] for a, b in segments],
                  hook=data.get("hook", ""), language=data.get("language"),
                  words=(base / words).resolve() if words else None)
