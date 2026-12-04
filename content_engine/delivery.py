"""The Consegna of a remake (docs/adr/0007): the Clips that passed, renamed with the time to post them, the TESTI
to post them by hand and the RAPPORTO with what was chosen, what was discarded and why. Also the scelta.json
Claude writes between the Shortlist and the montaggio. Nothing here goes on the network: Bogdan posts."""
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.cover import COVER, GRID_COVER
from content_engine.errors import ChoiceError
from content_engine.gate import BY_EYE
from content_engine.moments import mmss
from content_engine.script import is_question

COVERS = {COVER: ".copertina.jpg", GRID_COVER: ".copertina-3x4.jpg"}     # the render's covers → the Consegna's

CLIP_KEYS = {"recipe", "description", "comment", "category", "rejected", "checked"}
JOIN_GAP = 10.0             # Segmenti closer than this read as one stretch of the Fonte


@dataclass
class ChosenClip:
    """One Clip of scelta.json: its Ricetta, the texts to post it and the visual check: the code of the version
    that passed it (`checked`, printed by remake), or why it failed (`rejected`)."""
    recipe: str
    description: str
    comment: str
    category: str = ""
    rejected: str = ""
    checked: str = ""


@dataclass
class Choice:
    clips: list
    discarded: list         # [{"candidate": n, "reason": "..."}]: Candidati of the Shortlist not chosen
    note: str = ""


@dataclass
class Outcome:
    """What happened to one chosen Clip."""
    recipe_id: str
    chosen: ChosenClip
    stage: str = ""         # where it stopped: testi, ricetta, montaggio, Cancello, a vista; "consegnata" when it
                            # passed
    reason: str = ""
    clip: Path | None = None
    sheet: Path | None = None
    span: str = ""          # where it comes from in the Fonte, "1:04:40–1:05:02"
    hook: str = ""
    version: str = ""       # the code of this montaggio of the Clip: what "checked" must say
    notices: list = field(default_factory=list)

    @property
    def ok(self):
        return self.stage == "consegnata"

    @property
    def seen(self):
        """The visual check was done on this very version of the Clip (not on one montata before)."""
        return bool(self.version) and self.chosen.checked == self.version




@dataclass
class Delivered:
    name: str               # the file in the Consegna, ore1730_<id>.mp4
    when: str               # the time to post it, Italian time
    day: int                # 0: the day of the Consegna, 1: the day after...
    outcome: Outcome

    @property
    def schedule(self):
        later = {0: "", 1: " di domani"}.get(self.day, f" fra {self.day} giorni")
        return f"{self.when}{later}"

    @property
    def covers(self):
        """The Clip's covers made by the render, and their names in the Consegna: {kind: (made, name)}."""
        clip, stem = self.outcome.clip, Path(self.name).stem
        if clip is None:
            return {}
        return {made: (clip.with_name(clip.stem + made), stem + named) for made, named in COVERS.items()
                if clip.with_name(clip.stem + made).is_file()}


def _text(item, key, where, required=True):
    v = item.get(key, None if required else "")
    if not isinstance(v, str) or (required and not v.strip()):
        raise ChoiceError(f"{where}: serve \"{key}\", un testo non vuoto")
    return v.strip()


def read_choice(path):
    """scelta.json, checked: every Ricetta it names is a .json file next to it, each named once."""
    path = Path(path)
    usage = ("scrivi {\"clips\": [{\"recipe\": \"<id>_01_slug.json\", \"description\": \"...\", \"comment\": "
             "\"domanda?\", \"category\": \"funny\"}], \"discarded\": [{\"candidate\": 2, \"reason\": \"...\"}]} "
             "(CLAUDE.md, remake)")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ChoiceError(f"{path} non è un JSON valido: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("clips"), list) or \
            set(data) - {"clips", "discarded", "note"}:
        raise ChoiceError(f"{path}: servono \"clips\" (e \"discarded\", \"note\"): {usage}")
    clips = []
    for n, item in enumerate(data["clips"], 1):
        where = f"{path.name}, clip {n}"
        if not isinstance(item, dict) or set(item) - CLIP_KEYS:
            raise ChoiceError(f"{where}: campi ammessi {', '.join(sorted(CLIP_KEYS))}: {usage}")
        chosen = ChosenClip(recipe=_text(item, "recipe", where), description=_text(item, "description", where),
                            comment=_text(item, "comment", where), category=_text(item, "category", where, False),
                            rejected=_text(item, "rejected", where, False), checked=item.get("checked", ""))
        if not isinstance(chosen.checked, str):
            raise ChoiceError(f"{where}: \"checked\" è il codice della versione controllata a vista, quello che "
                              "remake scrive nel rapporto (per esempio \"checked\": \"3fa9c1\")")
        if not is_question(chosen.comment):
            raise ChoiceError(f"{where}: \"comment\" è la domanda del primo commento, vera e specifica sulla clip "
                              f"(finisce con ?): {chosen.comment!r}")
        name = chosen.recipe
        if Path(name).name != name or not name.endswith(".json") or not (path.parent / name).is_file():
            raise ChoiceError(f"{where}: \"recipe\" è il nome di un file .json in {path.parent}: {name!r}")
        if any(c.recipe == name for c in clips):
            raise ChoiceError(f"{where}: la ricetta {name} è già nella scelta")
        clips.append(chosen)
    discarded = data.get("discarded", [])
    if not isinstance(discarded, list) or not all(
            isinstance(d, dict) and isinstance(d.get("candidate"), int) and isinstance(d.get("reason"), str)
            and d["reason"].strip() for d in discarded):
        raise ChoiceError(f"{path}: \"discarded\" vuole [{{\"candidate\": 2, \"reason\": \"perché no\"}}]")
    note = data.get("note", "")
    if not isinstance(note, str):
        raise ChoiceError(f"{path}: \"note\" è un testo")
    return Choice(clips=clips, discarded=discarded, note=note)


def source_span(segments):
    """Where a Clip comes from in the Fonte, without its preview (a first Segmento taken from later on):
    "1:04:40–1:05:02", or "1:40–1:52, 5:02–5:10" when the story jumps."""
    story = segments[1:] if len(segments) > 1 and segments[0][0] > segments[1][0] else segments
    stretches = []
    for a, b, *_ in sorted(story):
        if stretches and a - stretches[-1][1] <= JOIN_GAP:
            stretches[-1][1] = max(stretches[-1][1], b)
        else:
            stretches.append([a, b])
    return ", ".join(f"{mmss(a)}–{mmss(b)}" for a, b in stretches)


def schedule(slots, n):
    """The times to post n Clips, in order, and the day each falls on: a time earlier than the one before is the
    next day (01:00 after 20:00)."""
    out, day, prev = [], 0, None
    for k in range(n):
        when = slots[k % len(slots)]
        if prev is not None and when <= prev:
            day += 1
        out.append((when, day))
        prev = when
    return out


def _checklist(paid, cover=False):
    items = ["Contenuto brandizzato attivo", "#ad nella descrizione", "Link alla campagna entro 30 minuti"] if paid \
        else []
    covers = ["Copertina caricata e ritaglio della griglia controllato"] if cover else []
    return items + covers + ["Primo commento fissato", "Risposte ai commenti nella prima ora"]


def texts(day, remake_id, profile, delivered):
    """TESTI_<day>.txt: for every Clip, when to post it and what to write. #ad only for a paid campaign: the
    Profilo decides it, as it decides the AD line in the picture."""
    tags = " ".join(profile.hashtags)
    lines = [f"TESTI · {remake_id} · {day}",
             f"Profilo: {profile.id} ({profile.name or '-'}) · campagna a pagamento: {'sì' if profile.paid else 'no'}"]
    if profile.default_slots:
        lines.append("Orari dello Studio (pubblico USA, ora italiana): per un altro pubblico mettili nel Profilo "
                     "(\"slots\").")
    for d in delivered:
        o = d.outcome
        description = " ".join(part for part in (o.chosen.description, "#ad" if profile.paid else "", tags) if part)
        covers = {kind: name for kind, (_, name) in d.covers.items()}
        cover = [" · ".join(f"{label}: {covers[kind]}" for kind, label in ((COVER, "Copertina"),
                                                                       (GRID_COVER, "griglia 3:4"))
                            if kind in covers)] if covers else []
        lines += ["", f"=== {d.name} · pubblica alle {d.schedule} ===", f"Categoria: {o.chosen.category or '-'}",
                  f"Momento: {o.span} della fonte", *cover, "Descrizione:", description,
                  "Primo commento (da fissare):", o.chosen.comment, "Checklist:",
                  *[f"[ ] {item}" for item in _checklist(profile.paid, bool(covers))]]
    return "\n".join(lines) + "\n"


def report(day, job, profile, choice, outcomes, delivered, candidates):
    """RAPPORTO.md: the Fonte, what was delivered, what was discarded and why, what is left to do by hand."""
    lines = [f"# Rapporto · {job['id']} · {day}", "", f"- Fonte: `{job['source']}`",
             f"- Diritti: {job['rights']} · Profilo: {profile.id} ({profile.name or '-'})",
             f"- Consegna: {len(delivered)} clip su {len(outcomes)} scelte · `{job['folder']}`", "", "## Consegnate"]
    for d in delivered:
        o = d.outcome
        seen = "fatto" if o.seen else f"**da fare** (poi \"checked\": \"{o.version}\")"
        lines.append(f"- `{d.name}` ({d.schedule}) · {o.recipe_id} · momento {o.span} · hook \"{o.hook}\" · "
                     f"Cancello ok · controllo a vista: {seen}")
        lines += [f"  - attenzione: {n}" for n in o.notices]
    if not delivered:
        lines.append("- nessuna: meglio zero clip che una clip debole")
    lines += ["", "## Scartate"]
    gone = [o for o in outcomes if not o.ok]
    for o in gone:
        sheet = f" · foglio: `revisione/{o.sheet.name}`" if o.sheet else ""
        lines.append(f"- {o.recipe_id} · {o.stage}: {o.reason}{sheet}")
    if not gone:
        lines.append("- nessuna")
    lines += ["", "## Candidati non scelti"]
    for d in choice.discarded:
        c = candidates[d["candidate"] - 1] if 0 < d["candidate"] <= len(candidates) else None
        when = f" ({mmss(c['start'])}–{mmss(c['end'])})" if c else ""
        lines.append(f"- candidato {d['candidate']}{when}: {d['reason']}")
    if not choice.discarded:
        lines.append("- nessuno segnato")
    if choice.note:
        lines += ["", "## Note", choice.note]
    lines += ["", "## Prima di mandare a Bogdan",
              f"- Controllo a vista su ogni foglio in `revisione/`: {' · '.join(BY_EYE)}.",
              "- Tutto sì: `\"checked\": \"<codice>\"` nella clip di scelta.json, con il codice scritto qui sopra "
              "(cambia a ogni montaggio: una clip rimontata va riguardata). Basta un no: `\"rejected\"` con il motivo. "
              "Poi rilancia lo stesso remake: non rimonta, rifà la Consegna.",
              "- Niente è stato pubblicato: le clip le pubblica Bogdan."]
    return "\n".join(lines) + "\n"


def clear(folder):
    """Empty a Consegna folder of what a remake wrote there before (nothing else is touched)."""
    covers = [f"ore[0-9][0-9][0-9][0-9]_*{named}" for named in COVERS.values()]
    for pattern in ("ore[0-9][0-9][0-9][0-9]_*.mp4", *covers, "TESTI_*.txt", "RAPPORTO.md", "revisione/*.review.png"):
        for old in folder.glob(pattern):
            old.unlink()


def deliver(folder, day, job, profile, choice, outcomes, candidates):
    """Write the Consegna into `folder`; returns what was delivered (Delivered)."""
    folder.mkdir(parents=True, exist_ok=True)
    clear(folder)
    passed = [o for o in outcomes if o.ok]
    delivered = [Delivered(f"ore{when.replace(':', '')}_{o.recipe_id}.mp4", when, later, o)
                 for (when, later), o in zip(schedule(profile.slots, len(passed)), passed)]
    for d in delivered:
        shutil.copy2(d.outcome.clip, folder / d.name)
        for made, name in d.covers.values():
            shutil.copy2(made, folder / name)
    sheets = [o.sheet for o in outcomes if o.sheet and o.sheet.is_file()]
    if sheets:
        (folder / "revisione").mkdir(exist_ok=True)
        for sheet in sheets:
            shutil.copy2(sheet, folder / "revisione" / sheet.name)
    if delivered:
        (folder / f"TESTI_{day}.txt").write_text(texts(day, job["id"], profile, delivered), encoding="utf-8")
    (folder / "RAPPORTO.md").write_text(report(day, job, profile, choice, outcomes, delivered, candidates),
                                        encoding="utf-8")
    return delivered
