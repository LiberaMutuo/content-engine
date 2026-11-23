"""Command line: python3 -m content_engine <command>."""
import argparse
import sys

from content_engine import doctor


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m content_engine",
                                 description="Strumenti di creazione contenuti di Bogdan.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="controlla che la sessione abbia tutto il necessario")
    args = ap.parse_args(argv)
    if args.command == "doctor":
        return doctor.main()
    return 2


if __name__ == "__main__":
    sys.exit(main())
