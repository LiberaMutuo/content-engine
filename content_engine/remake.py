"""remake: from a Fonte to the Consegna, in runs of the same command (docs/adr/0007).
1. No scelta.json yet: the Shortlist (or the one already there, if it is of this Fonte and language), then a stop,
   so that Claude chooses the Momenti and writes the Ricette and work/<id>/scelta.json.
2. With scelta.json: every chosen Ricetta montata (again only when something it is made from changed), passed
   through the Cancello, and the Consegna written: the Clips that passed, TESTI and RAPPORTO. Run it again after
   the visual check."""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from content_engine.copygate import check_post
from content_engine.delivery import Outcome, deliver, read_choice, source_span
from content_engine.errors import ChoiceError, EngineError, RecipeError
from content_engine.gate import gate
from content_engine.ids import is_valid_id
from content_engine.profiles import find_profile
from content_engine.recipe import RIGHTS, load_recipe, rights_problem
from content_engine.sources import DEFAULT_MARGIN, open_source

ENGINE = Path(__file__).resolve().parent


@dataclass
class Job:
    """One remake: the Fonte, its folder of work, the base dei diritti, the Profilo and the language."""
    remake_id: str
    source: object              # the Sorgente (content_engine.sources)
    rights: str
    profile: object             # the Profilo (content_engine.profiles)
    language: str | None
    margin: float
    work: Path

    @property
    def defaults(self):
        """What every Ricetta of the job gets from the command."""
        out = {"source": self.source.ref, "rights": self.rights, "profile": str(self.profile.path)}
        if self.language:
            out["language"] = self.language
        return out


@dataclass
class RemakeResult:
    stage: str                      # "shortlist" (stopped for the choice) or "consegna"
    remake_id: str
    shortlist: Path | None = None
    candidates: int = 0
    folder: Path | None = None      # the Consegna
    delivered: list = field(default_factory=list)       # Delivered
    discarded: list = field(default_factory=list)       # Outcome
    notices: list = field(default_factory=list)

    @property
    def to_check(self):
        """Delivered Clips still waiting for the visual check of their current version."""
        return [d for d in self.delivered if not d.outcome.seen]


def _listing(path):
    """work/<id>/shortlist.json, or None when there is none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ChoiceError(f"la shortlist {path} non si legge ({e}): cancellala e rilancia remake")
    if not isinstance(data, dict) or not isinstance(data.get("source"), str):
        raise ChoiceError(f"la shortlist {path} non dice da quale fonte viene: cancellala e rilancia remake")
    return data


def _stamp(path):
    """work/<id ricetta>/remake.json: what the Clip was made from and its render notices. A broken one is just
    made again."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def engine_version():
    """A fingerprint of the engine's code: a Clip made by another version is made again."""
    h = hashlib.sha1()
    for p in sorted(ENGINE.glob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def _key(job, path, version):
    """Everything a Clip is made from: the Ricetta, the Profilo, the Fonte, the language, the margin, the engine."""
    parts = [path.read_bytes(), job.profile.path.read_bytes(), json.dumps(job.defaults, sort_keys=True).encode(),
             str(job.margin).encode(), version.encode()]
    return hashlib.sha1(b"\0".join(parts)).hexdigest()


def _same_source(value, base, job):
    try:
        return open_source(value, base, job.margin).ref == job.source.ref
    except EngineError:
        return False


def _same_profile(value, base, job):
    try:
        return find_profile(value, base).path == job.profile.path
    except EngineError:
        return False


def make_clip(chosen, job, seen, rerender, version):
    """One chosen Ricetta of scelta.json through the montaggio and the Cancello: its Outcome."""
    from content_engine.render import render
    path = job.work / chosen.recipe
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}                                   # load_recipe says what is wrong with it
    data = data if isinstance(data, dict) else {}
    rid = str(data.get("id") or path.stem)
    out = Outcome(recipe_id=rid, chosen=chosen, hook=str(data.get("hook", "")).replace("\n", " ").replace("*", ""))
    stamp_path = Path("work") / rid / "remake.json"
    stamp = _stamp(stamp_path) if is_valid_id(rid) else {}
    if chosen.rejected:
        out.stage, out.reason = "a vista", chosen.rejected
        sheet = Path("out") / rid / f"{rid}.review.png"
        out.sheet, out.notices = (sheet if sheet.is_file() else None), stamp.get("notices", [])
        return out
    texts = check_post(chosen.description, chosen.comment)
    if not texts.ok:                                # the Cancello del copy, before any montaggio
        out.stage, out.reason = "testi", "; ".join(texts.reasons)
        return out
    problems = []
    if data.get("rights", job.rights) != job.rights:
        problems.append(f"diritti \"{data['rights']}\" nella ricetta, diversi da --diritti {job.rights}")
    if "profile" in data and not _same_profile(data["profile"], path.parent, job):
        problems.append(f"profilo \"{data['profile']}\" nella ricetta, diverso da --profilo {job.profile.id}")
    if "source" in data and not _same_source(data["source"], path.parent, job):
        problems.append(f"fonte \"{data['source']}\" nella ricetta, diversa da quella del comando "
                        f"({job.source.ref})")
    if rid in seen:
        problems.append(f"l'id {rid} è già di un'altra ricetta della scelta")
    if problems:
        out.stage, out.reason = "ricetta", "; ".join(problems)
        return out
    seen.add(rid)
    try:
        recipe = load_recipe(path, job.defaults)
    except EngineError as e:
        out.stage, out.reason = "ricetta", str(e)
        return out
    out.span = source_span(recipe.segments)
    clip, info = Path("out") / recipe.id / f"{recipe.id}.mp4", Path("work") / recipe.id / "clip.json"
    key = _key(job, path, version)
    try:
        if rerender or not (clip.is_file() and info.is_file() and stamp.get("key") == key):
            stamp = {"key": key, "notices": render(recipe, margin=job.margin).notices}
            stamp_path.write_text(json.dumps(stamp, ensure_ascii=False), encoding="utf-8")
        checked = gate(clip)
    except EngineError as e:
        out.stage, out.reason = "montaggio", str(e)
        return out
    out.clip, out.sheet, out.notices = clip, checked.sheet, stamp.get("notices", []) + checked.notices
    out.version = key[:6]
    if not checked.ok:
        out.stage, out.reason = "Cancello", "; ".join(checked.reasons)
        return out
    out.stage = "consegnata"
    return out


def open_job(ref, rights, profile, remake_id, language, margin):
    """The job of a remake, checked before any work: rights, Profilo, language, Fonte, id, and that work/<id>/
    belongs to this Fonte."""
    if rights not in RIGHTS:
        raise RecipeError(rights_problem(rights))
    cwd = Path.cwd()
    prof = find_profile(profile, cwd)
    language = language or prof.language
    if language:
        from content_engine.transcript import check_language
        check_language(language)
    source = open_source(ref, cwd, margin)
    rid = remake_id or source.default_id
    if not is_valid_id(rid):
        raise RecipeError(f"--id non valido: {rid!r} (solo lettere, numeri, _ e -, senza spazi né /)")
    job = Job(rid, source, rights, prof, language, margin, Path("work") / rid)
    listing = _listing(job.work / "shortlist.json")
    if listing is not None and (not _same_fonte(listing["source"], source) or listing.get("rights") != rights):
        raise RecipeError(f"work/{rid} è il lavoro di un'altra fonte o di altri diritti ({listing['source']}, "
                          f"{listing.get('rights')}): usa un altro --id")
    return job, listing


def _same_fonte(stored, source):
    """The Fonte of the shortlist is this one: the same link or file, or a file with the same name and, when the
    old one is still there, the same size (the project folder was moved or copied)."""
    if stored == source.ref:
        return True
    here, there = Path(source.ref), Path(stored)
    return here.is_file() and here.name == there.name and (not there.exists()
                                                           or there.stat().st_size == here.stat().st_size)


def remake(ref, rights, profile, remake_id=None, language=None, rerender=False, margin=DEFAULT_MARGIN, today=None):
    """One run of remake in the current folder (the project: profiles/, work/, out/)."""
    from content_engine.shortlist import make_shortlist
    job, listing = open_job(ref, rights, profile, remake_id, language, margin)
    if not (job.work / "scelta.json").is_file():
        result = RemakeResult(stage="shortlist", remake_id=job.remake_id,
                              shortlist=(job.work / "SHORTLIST.md").resolve())
        if listing is not None and (not job.language or listing.get("language") == job.language):
            result.candidates = len(listing.get("candidates", []))
            result.notices.append(f"shortlist già pronta in {job.work}: riuso quella")
        else:
            made = make_shortlist(job.source, job.remake_id, rights, language=job.language)
            result.candidates, result.notices = made.candidates, list(made.notices)
        return result
    choice = read_choice(job.work / "scelta.json")
    notices = []
    if listing is not None and job.language and listing.get("language") != job.language:
        notices.append(f"la Shortlist è in {listing.get('language')}, le clip in {job.language}: i tempi delle "
                       "parole nelle ricette vengono dalla Shortlist")
    version, seen = engine_version(), set()
    outcomes = [make_clip(chosen, job, seen, rerender, version) for chosen in choice.clips]
    folder = (Path("out") / "consegna" / job.remake_id).resolve()
    day = (today or date.today()).isoformat()
    delivered = deliver(folder, day, {"id": job.remake_id, "source": job.source.ref, "rights": rights,
                                      "folder": folder},
                        job.profile, choice, outcomes, (listing or {}).get("candidates", []))
    return RemakeResult(stage="consegna", remake_id=job.remake_id, folder=folder, delivered=delivered,
                        discarded=[o for o in outcomes if not o.ok], notices=notices)
