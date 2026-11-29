"""Reading the fields of a JSON the engine is given (a Ricetta, a Profilo) with their defaults: every wrong value
stops with the field's name and what to write instead, in plain Italian."""
from content_engine.errors import RecipeError


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def italian_number(n):
    """A number as Italian writes it: 0,5."""
    return f"{n:g}".replace(".", ",")


class Fields:
    """One JSON object's fields. `error` is the error to raise, `where` says whose fields they are
    (" nel profilo uno"): it follows the field's name in every message."""

    def __init__(self, data, base_dir, error=RecipeError, where=""):
        self.data, self.base_dir, self.error, self.where = data, base_dir, error, where

    def fail(self, key, why):
        raise self.error(f"\"{key}\" non valido{self.where}: {self.data.get(key)!r}. {why}")

    def value(self, key, default):
        """The field, or its default when it is missing. An explicit null is an error unless null is the default."""
        if key in self.data and self.data[key] is None and default is not None:
            self.fail(key, "Non può essere vuoto (null): togli il campo per avere il valore di default.")
        return self.data.get(key, default)

    def choice(self, key, choices, default):
        v = self.value(key, default)
        if v not in choices:
            self.fail(key, f"Valori ammessi: {', '.join(str(c) for c in choices if c is not None)}.")
        return v

    def number(self, key, default, lo=None, hi=None, integer=False):
        v = self.value(key, default)
        if v is None:
            return None
        if not is_number(v) or (lo is not None and v < lo) or (hi is not None and v > hi):
            limits = f" tra {italian_number(lo)} e {italian_number(hi)}" if lo is not None and hi is not None else (
                f" da {italian_number(lo)} in su" if lo is not None else "")
            self.fail(key, f"Serve un numero{limits}.")
        return int(round(v)) if integer else float(v)

    def flag(self, key, default):
        v = self.value(key, default)
        if v is None and default is None:
            return None
        if not isinstance(v, bool):
            self.fail(key, "Serve true o false.")
        return v

    def text(self, key, default=""):
        v = self.value(key, default)
        if v is None:
            return None
        if not isinstance(v, str):
            self.fail(key, "Serve un testo.")
        return v

    def file(self, key, value):
        path = (self.base_dir / str(value)).resolve()
        if not path.is_file():
            raise self.error(f"\"{key}\"{self.where}: file non trovato: {path}")
        return path

    def logo(self):
        v = self.data.get("logo")
        if v is None:
            return None
        if not isinstance(v, dict) or "file" not in v or set(v) - {"file", "w", "y"}:
            self.fail("logo", "Serve {\"file\": \"logo.png\", \"w\": 380, \"y\": 176} (solo file, w, y).")
        out = {"file": self.file("logo", v["file"])}
        for k, lo in (("w", 40), ("y", 0)):
            if k in v:
                if not is_number(v[k]) or not lo <= v[k] <= 1900:
                    self.fail("logo", f"\"{k}\" deve essere un numero di pixel da {lo} a 1900.")
                out[k] = int(v[k])
        return out

    def channel(self):
        """The channel of the card hook: {"name", "handle"} and the avatar file, if any."""
        v = self.value("channel", {})
        if not isinstance(v, dict) or set(v) - {"name", "handle", "avatar"} or \
                not all(isinstance(v.get(k, ""), str) for k in ("name", "handle", "avatar")):
            self.fail("channel", "Serve {\"name\": \"WastedClips\", \"handle\": \"@wastedclips79\", "
                                 "\"avatar\": \"file.png\"} (solo name, handle, avatar).")
        out = {"name": v.get("name", ""), "handle": v.get("handle", "")}
        if v.get("avatar"):
            out["avatar"] = self.file("channel", v["avatar"])
        return out

    def language(self):
        """The language of the subtitles (a Whisper code), or None to detect it."""
        language = self.text("language", None)
        if language is not None:
            from content_engine.transcript import check_language
            try:
                check_language(language)
            except RecipeError as e:
                raise self.error(f"\"language\"{self.where}: {e}")
        return language
