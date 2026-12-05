"""Command-line interface."""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from ingest.checks import check_document
from ingest.dataset import SUITES, generate
from ingest.evaluate import evaluate
from ingest.invoice.form import process_invoice, unavailable_form
from ingest.llm import LocalModel, ModelError
from ingest.models import ParsedDocument
from ingest.parse import ParseError, parse_file


def _evaluate(args: argparse.Namespace) -> int:
    report = evaluate(args.directory, mode=args.mode)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0


def _make_dataset(args: argparse.Namespace) -> int:
    seeds = tuple(range(1, args.seeds + 1))
    print(generate(args.directory, seeds=seeds, suite=args.suite))
    return 0


def _serve(args: argparse.Namespace) -> int:
    from ingest.web.serve import serve

    return serve(port=args.port, reports=args.reports, dev_origin=args.dev_origin)


def _invoice(document: ParsedDocument) -> dict:
    """The standard form. Without a working model it is `unverified` with the reason."""
    try:
        with LocalModel() as model:
            return process_invoice(document, model.ask)
    except ModelError as error:
        print(f"model unavailable: {error}", file=sys.stderr)
        return unavailable_form(str(error))


def _write_json(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse(args: argparse.Namespace) -> int:
    document = parse_file(args.file)
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.out / args.file.stem
    status, checks = "unverified", []
    if args.type == "invoice":
        form = _invoice(document)
        _write_json(base.with_name(base.name + ".invoice.json"), form)
        status, checks = form["status"], [form["checks"]]
    elif args.type:
        status, results = check_document(document, args.type)
        checks = [[asdict(c) for c in table] for table in results]
    _write_json(base.with_name(base.name + ".json"),
                document.to_dict() | {"status": status, "checks": checks})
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
    dataset.add_argument("--suite", choices=SUITES, default="default",
                         help="dataset layout suite to generate")
    dataset.add_argument("--seeds", type=int, default=3,
                         help="number of random seeds to generate (default: 3)")
    dataset.set_defaults(run=_make_dataset)
    measure = commands.add_parser("evaluate", help="measure accuracy on a dataset")
    measure.add_argument("directory", type=Path)
    measure.add_argument("--out", type=Path, required=True)
    measure.add_argument("--mode", choices=("hybrid", "direct"), default="hybrid",
                         help="invoice extraction mode: hybrid (default) or direct LLM baseline")
    measure.set_defaults(run=_evaluate)
    web = commands.add_parser("serve", help="run the local web dashboard on 127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--reports", type=Path, default=Path("out"))
    web.add_argument("--dev-origin", type=str, default=None)
    web.set_defaults(run=_serve)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ParseError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
