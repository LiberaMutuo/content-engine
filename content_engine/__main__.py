"""Command line: python3 -m content_engine <command>."""
import argparse
import sys

from content_engine import doctor
from content_engine.sources import DEFAULT_MARGIN, MAX_MARGIN

GATE_DISCARDED = 3        # exit code of a Clip the Cancello discards (2 is argparse's, for a wrong command)


def render_command(args):
    from content_engine.errors import EngineError
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    try:
        result = render(load_recipe(args.recipe), margin=args.margin)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    for note in result.notices:
        print(f"attenzione: {note}")
    print(result.clip)
    return 0


def shortlist_command(args):
    from pathlib import Path
    from content_engine.errors import EngineError
    from content_engine.recipe import RIGHTS, rights_problem
    from content_engine.shortlist import make_shortlist
    from content_engine.sources import open_source
    if args.rights not in RIGHTS:
        print(f"errore: {rights_problem(args.rights)}", file=sys.stderr)
        return 1
    try:
        if args.language:
            from content_engine.transcript import check_language
            check_language(args.language)
        source = open_source(args.source, Path.cwd())
        result = make_shortlist(source, args.id or source.default_id, args.rights, language=args.language,
                                max_candidates=args.max)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    for note in result.notices:
        print(f"attenzione: {note}")
    print(f"{result.candidates} candidati")
    print(result.markdown.resolve())
    return 0


def gate_command(args):
    from content_engine.errors import EngineError
    from content_engine.gate import BY_EYE, gate
    try:
        result = gate(args.clip, min_secs=args.min_secs, max_secs=args.max_secs)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    for notice in result.notices:
        print(f"attenzione: {notice}")
    for c in result.checks:
        print(f"{c.name}: {'ok' if c.ok else 'NO'} · {c.detail}")
    print(f"esito: {'ok' if result.ok else 'scartata'}")
    for reason in result.reasons:
        print(f"  - {reason}")
    print(f"foglio di revisione: {result.sheet}")
    print("controllo a vista: " + " · ".join(BY_EYE))
    return 0 if result.ok else GATE_DISCARDED


def profile_command(args):
    from pathlib import Path

    from content_engine.errors import EngineError
    from content_engine.profiles import WIDEST, find_profile
    try:
        p = find_profile(args.profile, Path.cwd())
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    hexa = "#{:02X}{:02X}{:02X}".format
    if p.min_secs or p.max_secs:
        durations = f"{p.min_secs or WIDEST[0]:g}–{p.max_secs or WIDEST[1]:g} s"
    else:
        durations = "quella del layout (gioco 8–18 s, parlato 15–45 s)"
    handle = p.channel.get("handle") if p.channel else None
    cta = (p.cta or "-").replace("\n", " / ")
    print(f"profilo {p.id} ok: {p.path}")
    print(f"  nome: {p.name or '-'} · lingua: {p.language or 'rilevata'} · a pagamento: {'sì' if p.paid else 'no'}")
    print(f"  colori: accento {hexa(*p.brand.accent)}, evidenza {hexa(*p.brand.highlight)}, riquadro "
          f"{hexa(*p.brand.box)} · font: {p.brand.font}")
    print(f"  logo: {p.logo['file'] if p.logo else '-'} · canale: {handle or '-'}")
    print(f"  cta: {cta} · hashtag: {' '.join(p.hashtags) or '-'} · durata: {durations}")
    print(f"  orari: {' · '.join(p.slots)} · voce: {'pulita' if p.voice == 'clean' else 'in primo piano'}")
    return 0


def remake_command(args):
    from content_engine.errors import EngineError
    from content_engine.gate import BY_EYE
    from content_engine.remake import remake
    try:
        r = remake(args.source, args.rights, profile=args.profile, remake_id=args.id, language=args.language,
                   rerender=args.rerender, margin=args.margin, footage=args.footage, fillers=args.fillers)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    for note in r.notices:
        print(f"attenzione: {note}")
    if r.stage == "taglio":
        print(f"taglio pronto: {r.cut_sheet} (girato {r.footage_secs:.1f} s → {r.kept_secs:.1f} s)")
        print(f"ricetta proposta: {r.recipe}")
        print(f"ora leggi TAGLIO.md, correggi la ricetta (hook, segmenti) e scrivi work/{r.remake_id}/scelta.json "
              "come dice CLAUDE.md (remake di un girato), poi rilancia lo stesso comando")
        return 0
    if r.stage == "shortlist":
        print(f"shortlist pronta: {r.shortlist} ({r.candidates} candidati)")
        print(f"ora scegli i Momenti, scrivi le ricette e work/{r.remake_id}/scelta.json come dice CLAUDE.md "
              "(remake), poi rilancia lo stesso comando")
        return 0
    for d in r.delivered:
        print(f"ok · {d.outcome.recipe_id} → {d.name} ({d.schedule})")
        for note in d.outcome.notices:
            print(f"  attenzione: {note}")
    for o in r.discarded:
        print(f"scartata · {o.recipe_id} · {o.stage}: {o.reason}")
    print(f"consegna: {r.folder} ({len(r.delivered)} clip)")
    print(f"rapporto: {r.folder / 'RAPPORTO.md'}")
    if r.to_check:
        print(f"da controllare a vista ({len(r.to_check)} clip), sui fogli in revisione/: " + " · ".join(BY_EYE))
        for d in r.to_check:
            print(f"  {d.outcome.recipe_id}: se va, \"checked\": \"{d.outcome.version}\"; se no, \"rejected\" "
                  "con il motivo")
        print("poi rilancia lo stesso comando")
    return 0


def copy_gate_command(args):
    import math
    from pathlib import Path

    from content_engine.copygate import WPS, check_script, check_text
    from content_engine.errors import EngineError
    from content_engine.script import load_script
    path = Path(args.file)
    try:
        if args.secs is not None and not (math.isfinite(args.secs) and 0 < args.secs <= 3600):
            raise EngineError("--secs sono i secondi che il testo deve durare letto a voce: un numero da 1 a 3600")
        if args.wps is not None and not (math.isfinite(args.wps) and 0.5 <= args.wps <= 10):
            raise EngineError("--wps sono le parole al secondo di chi legge: un numero tra 0,5 e 10 (di solito 2–3)")
        if path.suffix.lower() == ".json":
            if args.secs:
                raise EngineError("--secs vale per i testi: uno Script ha già la sua durata in \"target_secs\"")
            result = check_script(load_script(path), wps=args.wps or WPS)
        else:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                raise EngineError(f"il testo {path} non si legge ({e}): controlla il percorso, serve un file .txt")
            result = check_text(text, secs=args.secs, wps=args.wps or WPS)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    print(f"esito: {'ok' if result.ok else 'scartato'}")
    for reason in result.reasons:
        print(f"  - {reason}")
    return 0 if result.ok else GATE_DISCARDED


def teleprompter_command(args):
    from pathlib import Path

    from content_engine.errors import EngineError
    from content_engine.script import load_script, teleprompter
    try:
        text = teleprompter(load_script(args.script), hook=args.hook)
        if args.out:
            try:
                Path(args.out).write_text(text, encoding="utf-8")
            except OSError as e:
                raise EngineError(f"non riesco a scrivere {args.out} ({e}): la cartella esiste?")
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    print(Path(args.out).resolve() if args.out else text, end="\n" if args.out else "")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m content_engine",
                                 description="Strumenti di creazione contenuti di Bogdan.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="controlla che la sessione abbia tutto il necessario").set_defaults(
        run=lambda args: doctor.main())
    p = sub.add_parser("render", help="monta una clip verticale da una ricetta")
    p.add_argument("recipe", help="percorso della ricetta JSON")
    p.add_argument("--margine", dest="margin", type=float, default=DEFAULT_MARGIN,
                   help=f"secondi scaricati in HD prima e dopo ogni segmento quando la fonte è un link "
                        f"(da 0 a {MAX_MARGIN:.0f}, default {DEFAULT_MARGIN:.0f})")
    p.set_defaults(run=render_command)
    p = sub.add_parser("shortlist", help="trova i momenti candidati in un video lungo")
    p.add_argument("source", help="il video di partenza: un file o un link YouTube")
    p.add_argument("--diritti", dest="rights", help="base dei diritti: campagna, cliente o proprio (obbligatoria)")
    p.add_argument("--id", help="nome della cartella in work/ (default: il nome del file, o youtube-<id> per un link)")
    p.add_argument("--lingua", dest="language",
                   help="forza la lingua della trascrizione (es. it) se il rilevamento sbaglia")
    p.add_argument("--max", type=int, default=12, help="quanti candidati al massimo (default 12)")
    p.set_defaults(run=shortlist_command)
    p = sub.add_parser("remake", help="dalla Fonte alla Consegna: shortlist, poi (con scelta.json) montaggio, "
                                       "Cancello e Consegna")
    p.add_argument("source", nargs="+",
                   help="file video, link YouTube o VOD Twitch; con --girato uno o più file o una cartella, in ordine")
    p.add_argument("--diritti", dest="rights", required=True, help="base dei diritti: campagna, cliente o proprio")
    p.add_argument("--girato", dest="footage", action="store_true",
                   help="i tuoi girati da montare: al posto della Shortlist, il Taglio di pause e ripartenze")
    p.add_argument("--intercalari", dest="fillers", action="store_true",
                   help="con --girato: il Taglio toglie anche ehm, uhm e simili")
    p.add_argument("--profilo", dest="profile", required=True,
                   help="il Profilo del cliente o del canale (profiles/<nome>.json)")
    p.add_argument("--id", help="nome della cartella di lavoro (di default dal nome del file o dal link)")
    p.add_argument("--lingua", dest="language", help="lingua del video (it, en...), se il rilevamento sbaglia")
    p.add_argument("--rimonta", dest="rerender", action="store_true", help="rimonta anche le clip già pronte")
    p.add_argument("--margine", dest="margin", type=float, default=DEFAULT_MARGIN,
                   help=f"secondi in più scaricati attorno a ogni segmento di un link (0-{MAX_MARGIN:g})")
    p.set_defaults(run=remake_command)
    p = sub.add_parser("profile", help="controlla un Profilo cliente o canale (profiles/<nome>.json)")
    p.add_argument("profile", help="il nome del profilo o il suo file .json")
    p.set_defaults(run=profile_command)
    p = sub.add_parser("gate", help="il Cancello: controlla una clip montata e scrive il Foglio di revisione")
    p.add_argument("clip", help="la clip, out/<id>/<id>.mp4")
    p.add_argument("--min", dest="min_secs", type=float,
                   help="durata minima in secondi (di solito 8 per il gioco, 15 per il parlato)")
    p.add_argument("--max", dest="max_secs", type=float,
                   help="durata massima in secondi (di solito 18 per il gioco, 45 per il parlato)")
    p.set_defaults(run=gate_command)
    p = sub.add_parser("copy-gate", help="il Cancello del copy: controlla uno Script (.json) o un testo")
    p.add_argument("file", help="uno Script .json oppure un testo (caption, descrizione)")
    p.add_argument("--secs", type=float, help="per un testo: i secondi che deve durare letto a voce")
    p.add_argument("--wps", type=float, help="parole al secondo di chi legge (default 2,5)")
    p.set_defaults(run=copy_gate_command)
    p = sub.add_parser("teleprompter", help="il testo da leggere mentre registri, da uno Script")
    p.add_argument("script", help="lo Script .json")
    p.add_argument("--hook", type=int, default=1, help="quale delle tre versioni dell'hook (default 1)")
    p.add_argument("--out", help="scrive il testo in questo file invece di stamparlo")
    p.set_defaults(run=teleprompter_command)
    args = ap.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
