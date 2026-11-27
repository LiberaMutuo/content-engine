"""Command line: python3 -m content_engine <command>."""
import argparse
import sys

from content_engine import doctor


def render_command(args):
    from content_engine.errors import EngineError
    from content_engine.recipe import load_recipe
    from content_engine.render import render
    try:
        result = render(load_recipe(args.recipe))
    except EngineError as e:
        print(f"errore: {e}", file=sys.stderr)
        return 1
    for note in result.notices:
        print(f"attenzione: {note}")
    print(result.clip)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m content_engine",
                                 description="Strumenti di creazione contenuti di Bogdan.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="controlla che la sessione abbia tutto il necessario").set_defaults(
        run=lambda args: doctor.main())
    p = sub.add_parser("render", help="monta una clip verticale da una ricetta")
    p.add_argument("recipe", help="percorso della ricetta JSON")
    p.set_defaults(run=render_command)
    args = ap.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
