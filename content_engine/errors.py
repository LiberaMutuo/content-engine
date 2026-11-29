"""Errors the engine shows to Bogdan: every message is plain Italian and says what to do."""


class EngineError(Exception):
    """Base for every error the command line prints instead of a traceback."""


class RecipeError(EngineError):
    """A Ricetta that cannot be used."""


class SourceError(EngineError):
    """A Fonte that cannot give a Sorgente."""


class RenderError(EngineError):
    """ffmpeg or the transcription failed while making the Clip."""


class ClipError(EngineError):
    """A Clip the Cancello cannot check."""


class ProfileError(EngineError):
    """A Profilo that cannot be used."""


class ChoiceError(EngineError):
    """A scelta.json (the Momenti Claude chose for a remake) that cannot be used."""


class ScriptError(EngineError):
    """A Script (the text of a reel, docs/adr/0008) that cannot be used."""


class FootageError(EngineError):
    """A girato (Bogdan's own takes, one or more files) that cannot be cut."""
