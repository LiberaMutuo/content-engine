"""remake: from a Fonte to the Consegna, in two runs of the same command (docs/adr/0007).
1. No scelta.json yet: the Shortlist, then a stop, so that Claude chooses the Momenti and writes the Ricette and
   work/<id>/scelta.json.
2. With scelta.json: every chosen Ricetta montata (again only when it changed), passed through the Cancello, and
   the Consegna written: the Clips that passed, TESTI and RAPPORTO. Run it again after the visual check."""
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from content_engine.delivery import Outcome, deliver, moment, read_choice
from content_engine.errors import EngineError, RecipeError
from content_engine.gate import gate
from content_engine.profiles import find_profile
from content_engine.recipe import RIGHTS, load_recipe, rights_problem
from content_engine.sources import DEFAULT_MARGIN, open_source


@dataclass
class RemakeResult:
    stage: str                      # "shortlist" (stopped for the choice) or "consegna"
    remake_id: str
    shortlist: Path | None = None
    candidates: int = 0
    folder: Path | None = None      # the Consegna
    delivered: list = field(default_factory=list)       # (name, time, days later, Outcome)
    discarded: list = field(default_factory=list)       # Outcome
    notices: list = field(default_factory=list)


def _fresh(clip, info, sources):
    """The Clip is there and newer than everything it was made from."""
    if not clip.is_file() or not info.is_file():
        return False
    made = clip.stat().st_mtime
    return all(made >= s.stat().st_mtime for s in sources if s is not None and s.is_file())


def montare(pick, work, defaults, rights, profile, rerender, margin):
    """One chosen Ricetta from scelta.json through the montaggio and the Cancello: its Outcome."""
    from content_engine.render import render
    path = work / pick.recipe
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}                                   # load_recipe says what is wrong with it
    data = data if isinstance(data, dict) else {}
    rid = str(data.get("id") or path.stem)
    out = Outcome(recipe_id=rid, pick=pick, hook=str(data.get("hook", "")).replace("\n", " ").replace("*", ""))
    if pick.rejected:
        out.stage, out.reason = "a vista", pick.rejected
        sheet = Path("out") / rid / f"{rid}.review.png"
        out.sheet = sheet if sheet.is_file() else None
        return out
    try:
        if data.get("rights", rights) != rights:
            raise RecipeError(f"diritti \"{data['rights']}\" nella ricetta, diversi da --diritti {rights}")
        if profile and data.get("profile", profile) != profile:
            raise RecipeError(f"profilo \"{data['profile']}\" nella ricetta, diverso da --profilo {profile}")
        recipe = load_recipe(path, defaults)
    except EngineError as e:
        out.stage, out.reason = "ricetta", str(e)
        return out
    out.recipe_id, out.moment = recipe.id, moment(recipe.segments)
    clip, info = Path("out") / recipe.id / f"{recipe.id}.mp4", Path("work") / recipe.id / "clip.json"
    try:
        if rerender or not _fresh(clip, info, [path, recipe.profile.path if recipe.profile else None]):
            out.notices = render(recipe, margin=margin).notices
        checked = gate(clip)
    except EngineError as e:
        out.stage, out.reason = "montaggio", str(e)
        return out
    out.clip, out.sheet = clip, checked.sheet
    if not checked.ok:
        out.stage, out.reason = "Cancello", "; ".join(checked.reasons)
        return out
    out.ok, out.stage = True, "consegnata"
    return out


def remake(ref, rights, profile=None, remake_id=None, language=None, rerender=False, margin=DEFAULT_MARGIN,
           today=None):
    """One run of remake in the current folder (the project: profiles/, work/, out/)."""
    from content_engine.shortlist import make_shortlist
    if rights not in RIGHTS:
        raise RecipeError(rights_problem(rights))
    cwd = Path.cwd()
    prof = find_profile(profile, cwd) if profile else None
    language = language or (prof.language if prof else None)
    if language:
        from content_engine.transcript import check_language
        check_language(language)
    source = open_source(ref, cwd, margin)
    rid = remake_id or source.default_id
    work = Path("work") / rid
    listing = work / "shortlist.json"
    if not (work / "scelta.json").is_file():
        result = RemakeResult(stage="shortlist", remake_id=rid, shortlist=(work / "SHORTLIST.md").resolve())
        if listing.is_file():
            result.candidates = len(json.loads(listing.read_text(encoding="utf-8")).get("candidates", []))
            result.notices.append(f"shortlist già pronta in {work}: riuso quella")
        else:
            made = make_shortlist(source, rid, rights, language=language)
            result.candidates, result.notices = made.candidates, list(made.notices)
        return result
    choice = read_choice(work / "scelta.json")
    meta = json.loads(listing.read_text(encoding="utf-8")) if listing.is_file() else {}
    defaults = {"source": meta.get("source") or source.ref, "rights": rights}
    if profile:
        defaults["profile"] = str(prof.path)
    if language:
        defaults["language"] = language
    outcomes = [montare(pick, work, defaults, rights, profile, rerender, margin) for pick in choice.clips]
    folder = (Path("out") / "consegna" / rid).resolve()
    day = (today or date.today()).isoformat()
    delivered = deliver(folder, day, {"id": rid, "source": defaults["source"], "rights": rights, "folder": folder},
                        prof, choice, outcomes, meta.get("candidates", []))
    return RemakeResult(stage="consegna", remake_id=rid, folder=folder, delivered=delivered,
                        discarded=[o for o in outcomes if not o.ok])
