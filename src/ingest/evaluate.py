"""Run a dataset through the parser and report accuracy."""
import json
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Literal

from ingest.checks import check_document
from ingest.invoice.direct import extract_direct
from ingest.invoice.form import process_invoice
from ingest.llm import Ask, LocalModel, ModelError
from ingest.models import ParsedDocument
from ingest.parse import ParseError, build_converter, parse_file
from ingest.scoring import FieldScore, LineItemScore, score_fields, score_line_items, score_tables
from ingest.web.facts import facts_from

EvalMode = Literal["hybrid", "direct"]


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


def _summarise_line_items(cases: list[dict]) -> dict | None:
    scored = [case["line_item_score"] for case in cases if "line_item_score" in case]
    if not scored:
        return None
    exp_items = sum(s["expected_items"] for s in scored)
    pred_items = sum(s["predicted_items"] for s in scored)
    exact_items = sum(s["exact_items"] for s in scored)
    exp_nums = sum(s["expected_nums"] for s in scored)
    matched_nums = sum(s["matched_nums"] for s in scored)
    return {
        "expected_items": exp_items,
        "predicted_items": pred_items,
        "exact_items": exact_items,
        "item_accuracy": _ratio(exact_items, exp_items),
        "expected_nums": exp_nums,
        "matched_nums": matched_nums,
        "numeric_accuracy": _ratio(matched_nums, exp_nums),
    }


def _numeric_exact(case: dict) -> bool:
    if "field_score" in case:
        total = case["field_score"]["fields"].get("totals.invoice_total")
        if total and not total["matched"]:
            return False
    if "line_item_score" in case:
        ls = case["line_item_score"]
        if ls["exact_items"] != ls["expected_items"] or ls["predicted_items"] != ls["expected_items"]:
            return False
    return True


def _summarise(cases: list[dict], mode: EvalMode = "hybrid") -> dict:
    total = lambda key: sum(case["score"][key] for case in cases)
    parsed = [case for case in cases if case["error"] is None]
    verified = [case for case in parsed if case["status"] == "verified"]
    wrong = sum(case["score"]["cells_ok"] < case["score"]["cells"] for case in verified)
    summary: dict = {
        "statuses": {s: sum(case["status"] == s for case in parsed) for s in STATUSES},
        "verified_but_wrong": _ratio(wrong, len(verified)),
        "cases": len(cases),
        "errors": len(cases) - len(parsed),
        "model_errors": sum("model_error" in case for case in parsed),
        "cell_accuracy": _ratio(total("cells_ok"), total("cells")),
        "number_recall": _ratio(total("nums_found"), total("nums")),
        "seconds_per_page": _ratio(sum(c["seconds"] for c in parsed), sum(c["pages"] for c in parsed)),
    }
    model_times = [c["model_seconds"] for c in parsed if "model_seconds" in c]
    if model_times:
        summary["avg_model_seconds"] = sum(model_times) / len(model_times)
    if field_metrics := _summarise_fields(cases):
        summary["field_metrics"] = field_metrics
    if line_metrics := _summarise_line_items(cases):
        summary["line_item_metrics"] = line_metrics
        # Accepted without warning: `verified` in hybrid mode; all non-model-error outputs in direct mode
        accepted = (
            [c for c in parsed if "model_error" not in c]
            if mode == "direct"
            else verified
        )
        silent_errors = sum(not _numeric_exact(c) for c in accepted)
        summary["accepted_cases"] = len(accepted)
        summary["silent_numeric_errors"] = silent_errors
        summary["silent_numeric_error_rate"] = _ratio(silent_errors, len(accepted))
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


def _run_case(document: ParsedDocument, case: dict, model: _SharedModel,
              mode: EvalMode = "hybrid") -> dict:
    doc_type = case["doc_type"]
    has_fields = "fields" in case
    has_items = "line_items" in case
    started = time.perf_counter()
    try:
        ask = model.ask() if doc_type == "invoice" else None
        if doc_type == "invoice" and (has_fields or has_items or mode == "direct"):
            if mode == "direct":
                form = extract_direct(document, ask)
                boxed_ids: set[str] = set()
            else:
                form = process_invoice(document, ask)
                facts = facts_from(document, form)
                boxed_ids = {v.id for v in facts.values if v.box is not None}
            elapsed = time.perf_counter() - started
            out: dict = {"status": form["status"], "model_seconds": elapsed}
            if has_fields:
                out["field_score"] = _serialize_field_score(
                    score_fields(case["fields"], form, boxed_ids))
            if has_items:
                out["line_item_score"] = asdict(score_line_items(case["line_items"], form))
            return out
        status = check_document(document, doc_type, ask)[0]
        return {"status": status, "model_seconds": time.perf_counter() - started}
    except ModelError as error:
        out = {"status": "unverified", "model_error": str(error),
               "model_seconds": time.perf_counter() - started}
        if has_fields:
            out["field_score"] = _serialize_field_score(score_fields(case["fields"], {}))
        if has_items:
            out["line_item_score"] = asdict(score_line_items(case["line_items"], {}))
        return out


def evaluate(dataset_dir: Path, parser: Callable[[Path], ParsedDocument] = parse_file,
             model: Callable[[], LocalModel] = LocalModel,
             mode: EvalMode = "hybrid") -> dict:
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
                if "line_items" in case:
                    result["line_item_score"] = asdict(score_line_items(case["line_items"], {}))
            else:
                predicted = [table.rows for table in document.tables]
                result |= {"seconds": document.seconds, "pages": document.page_count,
                           "error": None} | _run_case(document, case, shared, mode=mode)
            result["score"] = asdict(score_tables(case["tables"], predicted))
            results.append(result)
    summary = _summarise(results, mode=mode)
    summary["by_variant"] = {
        variant: _summarise([c for c in results if c["variant"] == variant], mode=mode)
        for variant in sorted({c["variant"] for c in results})}
    layouts = sorted({c["layout"] for c in results if "layout" in c})
    if layouts:
        summary["by_layout"] = {
            layout: _summarise([c for c in results if c.get("layout") == layout], mode=mode)
            for layout in layouts}
    return {
        "dataset": dataset_dir.name,
        "mode": mode,
        "generated": bool(truth.get("generated", False)),
        "cases": results,
        "summary": summary,
    }
