"""Command-line interface."""
import argparse
import json
import sys
from pathlib import Path

from ingest.parse import ParseError, parse_file


def _parse(args: argparse.Namespace) -> int:
    document = parse_file(args.file)
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / args.file.stem
    base.with_name(base.name + ".json").write_text(
        json.dumps(document.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    base.with_name(base.name + ".md").write_text(document.markdown, encoding="utf-8")
    print(f"{args.file.name}: {len(document.tables)} table(s) in {document.seconds:.1f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ingest")
    commands = parser.add_subparsers(required=True)
    parse = commands.add_parser("parse", help="parse one document to JSON and Markdown")
    parse.add_argument("file", type=Path)
    parse.add_argument("--out", type=Path, required=True)
    parse.set_defaults(run=_parse)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ParseError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
