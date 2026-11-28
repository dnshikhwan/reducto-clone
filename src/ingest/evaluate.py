"""Run a dataset through the parser and report accuracy."""
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import partial
from pathlib import Path

from ingest.checks import check_document
from ingest.models import ParsedDocument
from ingest.parse import ParseError, build_converter, parse_file
from ingest.scoring import score_tables


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


STATUSES = ("verified", "unverified", "low_confidence")


def _summarise(cases: list[dict]) -> dict:
    total = lambda key: sum(case["score"][key] for case in cases)
    parsed = [case for case in cases if case["error"] is None]
    verified = [case for case in parsed if case["status"] == "verified"]
    wrong = sum(case["score"]["cells_ok"] < case["score"]["cells"] for case in verified)
    return {
        "statuses": {s: sum(case["status"] == s for case in parsed) for s in STATUSES},
        "verified_but_wrong": _ratio(wrong, len(verified)),
        "cases": len(cases),
        "errors": len(cases) - len(parsed),
        "cell_accuracy": _ratio(total("cells_ok"), total("cells")),
        "number_recall": _ratio(total("nums_found"), total("nums")),
        "seconds_per_page": _ratio(sum(c["seconds"] for c in parsed), sum(c["pages"] for c in parsed)),
    }


def evaluate(dataset_dir: Path, parser: Callable[[Path], ParsedDocument] = parse_file) -> dict:
    if parser is parse_file:  # load Docling's models once, not per document
        parser = partial(parse_file, converter=build_converter())
    truth = json.loads((dataset_dir / "truth.json").read_text(encoding="utf-8"))
    results = []
    for case in truth["cases"]:
        result = {key: case[key] for key in ("id", "variant", "doc_type")}
        try:
            document = parser(dataset_dir / case["file"])
        except ParseError as error:
            predicted = []
            result |= {"seconds": 0.0, "pages": 0, "error": str(error), "status": None}
        else:
            predicted = [table.rows for table in document.tables]
            result |= {"seconds": document.seconds, "pages": document.page_count, "error": None,
                       "status": check_document(document, case["doc_type"])[0]}
        result["score"] = asdict(score_tables(case["tables"], predicted))
        results.append(result)
    summary = _summarise(results)
    summary["by_variant"] = {
        variant: _summarise([c for c in results if c["variant"] == variant])
        for variant in sorted({c["variant"] for c in results})}
    return {"cases": results, "summary": summary}
