"""Command-line interface."""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from ingest.checks import check_document
from ingest.dataset import generate
from ingest.evaluate import evaluate
from ingest.parse import ParseError, parse_file


def _evaluate(args: argparse.Namespace) -> int:
    report = evaluate(args.directory)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


def _make_dataset(args: argparse.Namespace) -> int:
    print(generate(args.directory))
    return 0


def _parse(args: argparse.Namespace) -> int:
    document = parse_file(args.file)
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / args.file.stem
    status, checks = check_document(document, args.type) if args.type else ("unverified", [])
    output = document.to_dict() | {
        "status": status, "checks": [[asdict(c) for c in table] for table in checks]}
    base.with_name(base.name + ".json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    base.with_name(base.name + ".md").write_text(document.markdown, encoding="utf-8")
    print(f"{args.file.name}: {len(document.tables)} table(s) in {document.seconds:.1f}s, {status}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ingest")
    commands = parser.add_subparsers(required=True)
    parse = commands.add_parser("parse", help="parse one document to JSON and Markdown")
    parse.add_argument("file", type=Path)
    parse.add_argument("--out", type=Path, required=True)
    parse.add_argument("--type", choices=("invoice", "statement"),
                       help="run the total checks for this kind of document")
    parse.set_defaults(run=_parse)
    dataset = commands.add_parser("make-dataset", help="generate test documents with answers")
    dataset.add_argument("directory", type=Path)
    dataset.set_defaults(run=_make_dataset)
    measure = commands.add_parser("evaluate", help="measure accuracy on a dataset")
    measure.add_argument("directory", type=Path)
    measure.add_argument("--out", type=Path, required=True)
    measure.set_defaults(run=_evaluate)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ParseError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
