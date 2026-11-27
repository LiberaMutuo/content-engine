"""Command line: python3 -m content_engine <command>."""
import argparse
import sys

from content_engine import doctor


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
    from content_engine.ids import slug
    from content_engine.recipe import RIGHTS, rights_problem
    from content_engine.shortlist import make_shortlist
    from content_engine.sources import YouTubeSource, open_source
    if args.rights not in RIGHTS:
        print(f"errore: {rights_problem(args.rights)}", file=sys.stderr)
        return 1
    try:
        if args.language:
            from content_engine.transcript import check_language
            check_language(args.language)
        sorgente = open_source(args.source, Path.cwd())
        default_id = (f"youtube-{sorgente.video_id}" if isinstance(sorgente, YouTubeSource)
                      else slug(sorgente.path.stem))
        result = make_shortlist(sorgente, args.id or default_id, args.rights, language=args.language,
                                max_candidates=args.max)
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    if result.notice:
        print(f"attenzione: {result.notice}")
    print(f"{result.candidates} candidati")
    print(result.markdown.resolve())
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m content_engine",
                                 description="Strumenti di creazione contenuti di Bogdan.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="controlla che la sessione abbia tutto il necessario").set_defaults(
        run=lambda args: doctor.main())
    p = sub.add_parser("render", help="monta una clip verticale da una ricetta")
    p.add_argument("recipe", help="percorso della ricetta JSON")
    p.add_argument("--margine", dest="margin", type=float, default=2.0,
                   help="secondi scaricati in HD prima e dopo ogni segmento quando la fonte è un link (default 2)")
    p.set_defaults(run=render_command)
    p = sub.add_parser("shortlist", help="trova i momenti candidati in un video lungo")
    p.add_argument("source", help="il video di partenza (per ora un file)")
    p.add_argument("--diritti", dest="rights", help="base dei diritti: campagna, cliente o proprio (obbligatoria)")
    p.add_argument("--id", help="nome della cartella in work/ (default: il nome del file)")
    p.add_argument("--lingua", dest="language",
                   help="forza la lingua della trascrizione (es. it) se il rilevamento sbaglia")
    p.add_argument("--max", type=int, default=12, help="quanti candidati al massimo (default 12)")
    p.set_defaults(run=shortlist_command)
    args = ap.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
