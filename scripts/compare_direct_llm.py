"""Head-to-head benchmark: Hybrid pipeline (Docling + Qwen labels + Python copy/verify)
vs. Direct-LLM baseline (Docling Markdown -> Qwen JSON) on clean and OCR-corrupted invoices."""
import argparse
import json
import re
import time
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path

from ingest.evaluate import _numeric_exact, _serialize_field_score, _summarise
from ingest.invoice.direct import extract_direct
from ingest.invoice.form import process_invoice
from ingest.llm import LocalModel, ModelError
from ingest.models import ParsedDocument, Table
from ingest.numbers import parse_number
from ingest.parse import build_converter, parse_file
from ingest.scoring import score_fields, score_line_items, score_tables
from ingest.web.facts import facts_from


def _fmt_like(original: str, value: Decimal) -> str:
    return f"{value:,.2f}" if "," in original else f"{value:.2f}"


def mutate_line_amount(doc: ParsedDocument, target_amount: str, delta: Decimal = Decimal("100.00")) -> ParsedDocument | None:
    """Mutate one occurrence of `target_amount` by `delta` in both tables and Markdown."""
    target_val = parse_number(target_amount)
    if target_val is None:
        return None
    new_tables: list[Table] = []
    replaced_text: tuple[str, str] | None = None
    for table in doc.tables:
        new_rows = []
        for row in table.rows:
            new_row = list(row)
            if replaced_text is None:
                for c, cell in enumerate(row):
                    if parse_number(cell) == target_val:
                        updated = _fmt_like(cell.strip(), target_val + delta)
                        new_row[c] = updated
                        replaced_text = (cell.strip(), updated)
                        break
            new_rows.append(new_row)
        new_tables.append(replace(table, rows=new_rows))
    if replaced_text is None:
        return None
    old_s, new_s = replaced_text
    new_md = re.sub(rf"(?<!\d){re.escape(old_s)}(?!\d)", new_s, doc.markdown, count=1)
    if new_md == doc.markdown:
        return None
    return replace(doc, tables=new_tables, markdown=new_md)


def drop_line_row(doc: ParsedDocument, target_amount: str) -> ParsedDocument | None:
    """Drop the line-item row holding `target_amount` from both tables and Markdown."""
    target_val = parse_number(target_amount)
    if target_val is None:
        return None
    new_tables: list[Table] = []
    dropped_cell: str | None = None
    for table in doc.tables:
        new_rows = []
        new_boxes = [] if table.cell_boxes else None
        for r, row in enumerate(table.rows):
            if dropped_cell is None and r > 0 and any(parse_number(c) == target_val for c in row):
                dropped_cell = next(c.strip() for c in row if parse_number(c) == target_val)
                continue
            new_rows.append(row)
            if new_boxes is not None:
                new_boxes.append(table.cell_boxes[r])
        new_tables.append(replace(table, rows=new_rows, cell_boxes=new_boxes))
    if dropped_cell is None:
        return None
    lines = doc.markdown.splitlines()
    removed = False
    kept_lines = []
    for line in lines:
        if not removed and dropped_cell in line and "|" in line:
            removed = True
            continue
        kept_lines.append(line)
    if not removed:
        return None
    return replace(doc, tables=new_tables, markdown="\n".join(kept_lines))


def _eval_one(doc: ParsedDocument, case: dict, ask, mode: str) -> dict:
    started = time.perf_counter()
    result = {
        "id": case["id"],
        "variant": case["variant"],
        "doc_type": case["doc_type"],
        "seconds": doc.seconds,
        "pages": doc.page_count,
        "error": None,
        "score": asdict(score_tables(case["tables"], [t.rows for t in doc.tables])),
    }
    if "layout" in case:
        result["layout"] = case["layout"]
    try:
        if mode == "direct":
            form = extract_direct(doc, ask)
            boxed_ids: set[str] = set()
        else:
            form = process_invoice(doc, ask)
            facts = facts_from(doc, form)
            boxed_ids = {v.id for v in facts.values if v.box is not None}
    except ModelError as err:
        result |= {
            "status": "unverified",
            "model_error": str(err),
            "model_seconds": time.perf_counter() - started,
        }
        if "fields" in case:
            result["field_score"] = _serialize_field_score(score_fields(case["fields"], {}))
        if "line_items" in case:
            result["line_item_score"] = asdict(score_line_items(case["line_items"], {}))
        return result

    result |= {"status": form["status"], "model_seconds": time.perf_counter() - started}
    if "fields" in case:
        result["field_score"] = _serialize_field_score(
            score_fields(case["fields"], form, boxed_ids)
        )
    if "line_items" in case:
        result["line_item_score"] = asdict(score_line_items(case["line_items"], form))
    return result


def run_comparison(dataset_dir: Path, parser=None, model_factory=LocalModel) -> dict:
    truth = json.loads((dataset_dir / "truth.json").read_text(encoding="utf-8"))
    cases = [c for c in truth["cases"] if c["doc_type"] == "invoice"]
    if parser is None:
        converter = build_converter()
        parser = lambda path: parse_file(path, converter=converter)

    parsed_docs: dict[str, ParsedDocument] = {}
    for idx, case in enumerate(cases, 1):
        print(f"[parse {idx}/{len(cases)}] {case['id']}", flush=True)
        parsed_docs[case["id"]] = parser(dataset_dir / case["file"])

    hybrid_cases: list[dict] = []
    direct_cases: list[dict] = []
    corrupt_hybrid: list[dict] = []
    corrupt_direct: list[dict] = []

    with model_factory() as model:
        for idx, case in enumerate(cases, 1):
            doc = parsed_docs[case["id"]]
            h = _eval_one(doc, case, model.ask, "hybrid")
            d = _eval_one(doc, case, model.ask, "direct")
            hybrid_cases.append(h)
            direct_cases.append(d)
            print(
                f"[clean {idx}/{len(cases)}] {case['id']}: "
                f"hybrid={h['status']} ({h['model_seconds']:.1f}s) | "
                f"direct=items:{d.get('line_item_score', {}).get('exact_items', '?')}/"
                f"{d.get('line_item_score', {}).get('expected_items', '?')} ({d['model_seconds']:.1f}s)",
                flush=True,
            )

        # Adversarial OCR-corruption benchmark on digital invoices
        digital_cases = [c for c in cases if c["variant"] == "digital" and c.get("line_items")]
        for idx, case in enumerate(digital_cases, 1):
            doc = parsed_docs[case["id"]]
            target_net = case["line_items"][1]["net_amount"] if len(case["line_items"]) > 1 else case["line_items"][0]["net_amount"]
            for kind, corrupt_doc in (
                ("digit_mutation", mutate_line_amount(doc, target_net)),
                ("dropped_row", drop_line_row(doc, target_net)),
            ):
                if corrupt_doc is None:
                    continue
                c_case = case | {"id": f"{case['id']}-{kind}", "corruption": kind}
                h_res = _eval_one(corrupt_doc, c_case, model.ask, "hybrid") | {"corruption": kind}
                d_res = _eval_one(corrupt_doc, c_case, model.ask, "direct") | {"corruption": kind}
                corrupt_hybrid.append(h_res)
                corrupt_direct.append(d_res)
                print(
                    f"[corrupt {idx}/{len(digital_cases)} {kind}] {case['id']}: "
                    f"hybrid={h_res['status']} | direct_exact={_numeric_exact(d_res)}",
                    flush=True,
                )

    def _corrupt_summary(results: list[dict], mode: str) -> dict:
        n = len(results)
        if not n:
            return {"cases": 0}
        if mode == "hybrid":
            caught = sum(r["status"] != "verified" for r in results)
            silent = sum(r["status"] == "verified" for r in results)
        else:
            # Direct LLM has no verification mechanism: all non-error outputs pass unflagged
            caught = 0
            silent = sum("model_error" not in r and not _numeric_exact(r) for r in results)
            hallucinated_exact = sum("model_error" not in r and _numeric_exact(r) for r in results)
            return {
                "cases": n,
                "caught": caught,
                "catch_rate": caught / n,
                "silent_errors": silent,
                "silent_error_rate": silent / n,
                "matched_original_truth": hallucinated_exact,
            }
        return {
            "cases": n,
            "caught": caught,
            "catch_rate": caught / n,
            "silent_errors": silent,
            "silent_error_rate": silent / n,
        }

    return {
        "dataset": dataset_dir.name,
        "clean": {
            "hybrid": {"summary": _summarise(hybrid_cases, mode="hybrid"), "cases": hybrid_cases},
            "direct": {"summary": _summarise(direct_cases, mode="direct"), "cases": direct_cases},
        },
        "corrupted": {
            "hybrid": {"summary": _corrupt_summary(corrupt_hybrid, "hybrid"), "cases": corrupt_hybrid},
            "direct": {"summary": _corrupt_summary(corrupt_direct, "direct"), "cases": corrupt_direct},
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare Hybrid vs Direct-LLM extraction.")
    ap.add_argument("directory", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    report = run_comparison(args.directory)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = {
        "clean_hybrid": report["clean"]["hybrid"]["summary"],
        "clean_direct": report["clean"]["direct"]["summary"],
        "corrupted_hybrid": report["corrupted"]["hybrid"]["summary"],
        "corrupted_direct": report["corrupted"]["direct"]["summary"],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
