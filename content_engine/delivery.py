"""The Consegna of a remake (docs/adr/0007): the Clips that passed, renamed with the time to post them, the TESTI
to post them by hand and the RAPPORTO with what was chosen, what was discarded and why. Also the scelta.json
Claude writes between the Shortlist and the montaggio. Nothing here goes on the network: Bogdan posts."""
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from content_engine.errors import ChoiceError
from content_engine.gate import BY_EYE
from content_engine.moments import mmss
from content_engine.profiles import SLOTS

PICK_KEYS = {"recipe", "description", "comment", "category", "rejected"}


@dataclass
class Pick:
    """One Clip of scelta.json: its Ricetta, the texts to post it and, after the visual check, why it is out."""
    recipe: str
    description: str
    comment: str
    category: str = ""
    rejected: str = ""


@dataclass
class Choice:
    clips: list
    discarded: list         # [{"candidate": n, "reason": "..."}]: Candidati of the Shortlist not chosen
    note: str = ""


@dataclass
class Outcome:
    """What happened to one chosen Clip."""
    recipe_id: str
    pick: Pick
    ok: bool = False
    stage: str = ""         # where it stopped: ricetta, montaggio, Cancello, a vista
    reason: str = ""
    clip: Path | None = None
    sheet: Path | None = None
    moment: str = ""        # its stretch of the Fonte, "1:04:40–1:05:02"
    hook: str = ""
    notices: list = field(default_factory=list)


def _text(item, key, where, required=True):
    v = item.get(key, "" if not required else None)
    if not isinstance(v, str) or (required and not v.strip()):
        raise ChoiceError(f"{where}: serve \"{key}\", un testo non vuoto")
    return v.strip()


def read_choice(path):
    """scelta.json, checked: every Ricetta it names must be next to it."""
    path = Path(path)
    usage = ("scrivi {\"clips\": [{\"recipe\": \"<id>_01_slug.json\", \"description\": \"...\", \"comment\": "
             "\"domanda?\", \"category\": \"funny\"}], \"discarded\": [{\"candidate\": 2, \"reason\": \"...\"}]} "
             "(CLAUDE.md, remake)")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ChoiceError(f"{path} non è un JSON valido: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("clips"), list) or set(data) - {"clips", "discarded",
                                                                                              "note"}:
        raise ChoiceError(f"{path}: servono \"clips\" (e \"discarded\", \"note\"): {usage}")
    clips = []
    for n, item in enumerate(data["clips"], 1):
        where = f"{path.name}, clip {n}"
        if not isinstance(item, dict) or set(item) - PICK_KEYS:
            raise ChoiceError(f"{where}: campi ammessi {', '.join(sorted(PICK_KEYS))}: {usage}")
        pick = Pick(recipe=_text(item, "recipe", where), description=_text(item, "description", where),
                    comment=_text(item, "comment", where), category=_text(item, "category", where, False),
                    rejected=_text(item, "rejected", where, False))
        if not (path.parent / pick.recipe).is_file():
            raise ChoiceError(f"{where}: la ricetta {pick.recipe} non c'è in {path.parent}")
        clips.append(pick)
    discarded = data.get("discarded", [])
    if not isinstance(discarded, list) or not all(
            isinstance(d, dict) and isinstance(d.get("candidate"), int) and isinstance(d.get("reason"), str)
            and d["reason"].strip() for d in discarded):
        raise ChoiceError(f"{path}: \"discarded\" vuole [{{\"candidate\": 2, \"reason\": \"perché no\"}}]")
    note = data.get("note", "")
    if not isinstance(note, str):
        raise ChoiceError(f"{path}: \"note\" è un testo")
    return Choice(clips=clips, discarded=discarded, note=note)


def moment(segments):
    """The stretch of the Fonte a Clip comes from (without its preview, when the first Segmento is one)."""
    story = segments[1:] if len(segments) > 1 and segments[0][0] > segments[1][0] else segments
    return f"{mmss(min(s[0] for s in story))}–{mmss(max(s[1] for s in story))}"


def slot(profile, k):
    """The time to post the k-th Clip of a Consegna, and the day after today it falls on."""
    slots = profile.slots if profile else SLOTS
    return slots[k % len(slots)], k // len(slots)


def _checklist(paid):
    items = ["Contenuto brandizzato attivo", "#ad nella descrizione", "Link alla campagna entro 30 minuti"] if paid \
        else []
    return items + ["Primo commento fissato", "Risposte ai commenti nella prima ora"]


def texts(day, remake_id, profile, delivered):
    """TESTI_<day>.txt: for every Clip, when to post it and what to write."""
    paid = bool(profile and profile.paid)
    tags = " ".join(profile.hashtags) if profile else ""
    default_slots = profile is None or tuple(profile.slots) == SLOTS
    lines = [f"TESTI · {remake_id} · {day}"]
    if profile:
        lines.append(f"Profilo: {profile.id} ({profile.name or '-'}) · campagna a pagamento: {'sì' if paid else 'no'}")
    if default_slots:
        lines.append("Orari dello Studio (pubblico USA, ora italiana): per un altro pubblico mettili nel Profilo "
                     "(\"slots\").")
    for name, when, later, o in delivered:
        description = " ".join(part for part in (o.pick.description, "#ad" if paid else "", tags) if part)
        lines += ["", f"=== {name} · pubblica alle {when}{f' (fra {later} giorni)' if later else ''} ===",
                  f"Categoria: {o.pick.category or '-'}", f"Momento: {o.moment} della fonte", "Descrizione:",
                  description, "Primo commento (da fissare):", o.pick.comment, "Checklist:",
                  *[f"[ ] {item}" for item in _checklist(paid)]]
    return "\n".join(lines) + "\n"


def report(day, meta, profile, choice, outcomes, delivered, candidates):
    """RAPPORTO.md: the Fonte, what was delivered, what was discarded and why, what is left to do by hand."""
    lines = [f"# Rapporto · {meta['id']} · {day}", "", f"- Fonte: `{meta['source']}`",
             f"- Diritti: {meta['rights']} · Profilo: {f'{profile.id} ({profile.name})' if profile else 'nessuno'}",
             f"- Consegna: {len(delivered)} clip su {len(outcomes)} scelte · `{meta['folder']}`", ""]
    lines.append("## Consegnate")
    for name, when, later, o in delivered:
        lines.append(f"- `{name}` ({when}{f', fra {later} giorni' if later else ''}) · {o.recipe_id} · momento "
                     f"{o.moment} · hook \"{o.hook}\" · Cancello ok")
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
              "- Basta un no: scrivi \"rejected\" con il motivo nella clip di scelta.json e rilancia lo stesso remake.",
              "- Niente è stato pubblicato: le clip le pubblica Bogdan."]
    return "\n".join(lines) + "\n"


def clear(folder):
    """Empty a Consegna folder of what a remake wrote there before (nothing else is touched)."""
    for pattern in ("*.mp4", "TESTI_*.txt", "RAPPORTO.md", "revisione/*.png"):
        for old in folder.glob(pattern):
            old.unlink()


def deliver(folder, day, meta, profile, choice, outcomes, candidates):
    """Write the Consegna into `folder`: returns the delivered (name, time, days later, Outcome)."""
    folder.mkdir(parents=True, exist_ok=True)
    clear(folder)
    delivered = []
    for o in [o for o in outcomes if o.ok]:
        when, later = slot(profile, len(delivered))
        name = f"ore{when.replace(':', '')}_{o.recipe_id}.mp4"
        shutil.copy2(o.clip, folder / name)
        delivered.append((name, when, later, o))
    sheets = [o.sheet for o in outcomes if o.sheet and o.sheet.is_file()]
    if sheets:
        (folder / "revisione").mkdir(exist_ok=True)
        for sheet in sheets:
            shutil.copy2(sheet, folder / "revisione" / sheet.name)
    if delivered:
        (folder / f"TESTI_{day}.txt").write_text(texts(day, meta["id"], profile, delivered), encoding="utf-8")
    (folder / "RAPPORTO.md").write_text(report(day, meta, profile, choice, outcomes, delivered, candidates),
                                        encoding="utf-8")
    return delivered
