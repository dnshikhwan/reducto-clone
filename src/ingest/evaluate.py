"""Run a dataset through the parser and report accuracy."""
import json
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict
from functools import partial
from pathlib import Path

from ingest.checks import check_document
from ingest.invoice.form import process_invoice
from ingest.llm import Ask, LocalModel, ModelError
from ingest.models import ParsedDocument
from ingest.parse import ParseError, build_converter, parse_file
from ingest.scoring import FieldScore, score_fields, score_tables
from ingest.web.facts import facts_from


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _f1(precision: float | None, recall: float | None) -> float | None:
    if not precision or not recall:
        return 0.0 if precision == 0.0 or recall == 0.0 else None
    return 2 * precision * recall / (precision + recall)


STATUSES = ("verified", "unverified", "low_confidence")


def _summarise_fields(cases: list[dict]) -> dict | None:
    scored = [case["field_score"] for case in cases if "field_score" in case]
    if not scored:
        return None
    expected = sum(s["expected"] for s in scored)
    predicted = sum(s["predicted"] for s in scored)
    correct = sum(s["correct"] for s in scored)
    with_box = sum(s["with_box"] for s in scored)
    precision = _ratio(correct, predicted)
    recall = _ratio(correct, expected)

    by_field: dict[str, dict] = {}
    field_ids = list(dict.fromkeys(fid for s in scored for fid in s["fields"]))
    for fid in field_ids:
        f_exp = f_pred = f_ok = f_box = 0
        for s in scored:
            entry = s["fields"].get(fid)
            if not entry:
                continue
            if entry["expected"] is not None:
                f_exp += 1
            if entry["predicted"] is not None:
                f_pred += 1
            if entry["expected"] is not None and entry["matched"]:
                f_ok += 1
                if entry["has_box"]:
                    f_box += 1
        fp = _ratio(f_ok, f_pred)
        fr = _ratio(f_ok, f_exp)
        by_field[fid] = {
            "expected": f_exp,
            "predicted": f_pred,
            "correct": f_ok,
            "with_box": f_box,
            "precision": fp,
            "recall": fr,
            "f1": _f1(fp, fr),
            "provenance": _ratio(f_box, f_ok),
        }

    return {
        "expected": expected,
        "predicted": predicted,
        "correct": correct,
        "with_box": with_box,
        "precision": precision,
        "recall": recall,
        "f1": _f1(precision, recall),
        "provenance": _ratio(with_box, correct),
        "by_field": by_field,
    }


def _summarise(cases: list[dict]) -> dict:
    total = lambda key: sum(case["score"][key] for case in cases)
    parsed = [case for case in cases if case["error"] is None]
    verified = [case for case in parsed if case["status"] == "verified"]
    wrong = sum(case["score"]["cells_ok"] < case["score"]["cells"] for case in verified)
    summary = {
        "statuses": {s: sum(case["status"] == s for case in parsed) for s in STATUSES},
        "verified_but_wrong": _ratio(wrong, len(verified)),
        "cases": len(cases),
        "errors": len(cases) - len(parsed),
        "model_errors": sum("model_error" in case for case in parsed),
        "cell_accuracy": _ratio(total("cells_ok"), total("cells")),
        "number_recall": _ratio(total("nums_found"), total("nums")),
        "seconds_per_page": _ratio(sum(c["seconds"] for c in parsed), sum(c["pages"] for c in parsed)),
    }
    if field_metrics := _summarise_fields(cases):
        summary["field_metrics"] = field_metrics
    return summary


def _serialize_field_score(score: FieldScore) -> dict:
    return {
        "expected": score.expected,
        "predicted": score.predicted,
        "correct": score.correct,
        "with_box": score.with_box,
        "fields": {
            m.field: {
                "expected": m.expected,
                "predicted": m.predicted,
                "matched": m.matched,
                "has_box": m.has_box,
            }
            for m in score.matches
        },
    }


class _SharedModel:
    """One model for every invoice of a run, started when the first one needs it."""

    def __init__(self, model: Callable[[], LocalModel], running: ExitStack):
        self._model, self._running = model, running
        self._ask: Ask | None = None
        self._failure: str | None = None  # why it did not start; not tried again

    def ask(self) -> Ask:
        if self._failure:
            raise ModelError(self._failure)
        if self._ask is None:
            try:
                self._ask = self._running.enter_context(self._model()).ask
            except ModelError as error:
                self._failure = str(error)
                raise
        return self._ask


def _run_case(document: ParsedDocument, case: dict, model: _SharedModel) -> dict:
    doc_type = case["doc_type"]
    has_fields = "fields" in case
    started = time.perf_counter()
    try:
        ask = model.ask() if doc_type == "invoice" else None
        if doc_type == "invoice" and has_fields:
            form = process_invoice(document, ask)
            elapsed = time.perf_counter() - started
            facts = facts_from(document, form)
            boxed_ids = {v.id for v in facts.values if v.box is not None}
            fscore = score_fields(case["fields"], form, boxed_ids)
            return {
                "status": form["status"],
                "model_seconds": elapsed,
                "field_score": _serialize_field_score(fscore),
            }
        status = check_document(document, doc_type, ask)[0]
        return {"status": status, "model_seconds": time.perf_counter() - started}
    except ModelError as error:
        out: dict = {"status": "unverified", "model_error": str(error),
                     "model_seconds": time.perf_counter() - started}
        if has_fields:
            out["field_score"] = _serialize_field_score(score_fields(case["fields"], {}))
        return out


def evaluate(dataset_dir: Path, parser: Callable[[Path], ParsedDocument] = parse_file,
             model: Callable[[], LocalModel] = LocalModel) -> dict:
    if parser is parse_file:  # load Docling's models once, not per document
        parser = partial(parse_file, converter=build_converter())
    truth = json.loads((dataset_dir / "truth.json").read_text(encoding="utf-8"))
    results = []
    with ExitStack() as running:
        shared = _SharedModel(model, running)
        for case in truth["cases"]:
            result = {key: case[key] for key in ("id", "variant", "doc_type")}
            if "layout" in case:
                result["layout"] = case["layout"]
            try:
                document = parser(dataset_dir / case["file"])
            except ParseError as error:
                predicted = []
                result |= {"seconds": 0.0, "pages": 0, "error": str(error), "status": None}
                if "fields" in case:
                    result["field_score"] = _serialize_field_score(score_fields(case["fields"], {}))
            else:
                predicted = [table.rows for table in document.tables]
                result |= {"seconds": document.seconds, "pages": document.page_count,
                           "error": None} | _run_case(document, case, shared)
            result["score"] = asdict(score_tables(case["tables"], predicted))
            results.append(result)
    summary = _summarise(results)
    summary["by_variant"] = {
        variant: _summarise([c for c in results if c["variant"] == variant])
        for variant in sorted({c["variant"] for c in results})}
    layouts = sorted({c["layout"] for c in results if "layout" in c})
    if layouts:
        summary["by_layout"] = {
            layout: _summarise([c for c in results if c.get("layout") == layout])
            for layout in layouts}
    return {
        "dataset": dataset_dir.name,
        "generated": bool(truth.get("generated", False)),
        "cases": results,
        "summary": summary,
    }
