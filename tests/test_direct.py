"""Tests for the direct-LLM baseline extractor, line-item scoring, and comparison harness."""
import json

from compare_direct_llm import drop_line_row, mutate_line_amount, run_comparison
from invoice_fixture import LABELS, fixture_doc, scripted

from ingest.evaluate import evaluate
from ingest.invoice.direct import extract_direct
from ingest.models import Box, ParsedDocument, Table, TextBlock
from ingest.scoring import score_line_items


def test_extract_direct_returns_standard_shape_without_sources():
    def fake_ask(prompt, schema):
        assert "line_items" in schema["properties"]
        assert "Kedai Contoh Sdn Bhd" in prompt
        return {
            "document": {
                "vendor": "Kedai Contoh Sdn Bhd",
                "customer": "Example Buyer Bhd",
                "invoice_number": "EX-001",
                "invoice_date": "1 Jan 2030",
                "due_date": "",
                "currency": "MYR",
                "po_number": "",
            },
            "line_items": [
                {"description": "Widget", "qty": "2 unit", "unit_price": "100.00",
                 "discount_pct": "10", "net_amount": "180.00", "tax_amount": "14.40"},
            ],
            "totals": {"net_total": "1100.00", "total_tax": "75.00", "invoice_total": "1235.02"},
        }

    form = extract_direct(fixture_doc(), fake_ask)
    assert form["status"] == "unverified"
    assert form["sources"] == {}
    assert form["document"]["vendor"] == "Kedai Contoh Sdn Bhd"
    assert form["document"]["due_date"] is None
    assert form["totals"]["invoice_total"] == "1235.02"
    assert len(form["line_items"]) == 1
    assert form["line_items"][0]["net_amount"] == "180.00"


def test_score_line_items_parses_compound_qty_and_flags_mismatches():
    truth = [
        {"qty": "2", "unit_price": "100.00", "net_amount": "180.00"},
        {"qty": "3", "unit_price": "50.00", "net_amount": "150.00"},
    ]
    form = {
        "line_items": [
            {"qty": "2 unit", "unit_price": "100.00", "net_amount": "180.00"},
            {"qty": "3", "unit_price": "50.00", "net_amount": "999.00"},
        ]
    }
    score = score_line_items(truth, form)
    assert (score.expected_items, score.predicted_items, score.exact_items) == (2, 2, 1)
    assert (score.expected_nums, score.matched_nums) == (6, 5)


def test_evaluate_direct_mode_reports_silent_numeric_errors_and_zero_provenance(tmp_path):
    (tmp_path / "inv.pdf").write_bytes(b"placeholder")
    case = {
        "id": "inv-1",
        "file": "inv.pdf",
        "doc_type": "invoice",
        "variant": "digital",
        "layout": "freetext-header",
        "tables": [[["No", "Desc", "Qty", "Price", "Amt"], ["1", "A", "2", "50.00", "100.00"]]],
        "fields": {
            "document.vendor": "Acme Co",
            "totals.invoice_total": "100.00",
        },
        "line_items": [{"qty": "2", "unit_price": "50.00", "net_amount": "100.00"}],
    }
    (tmp_path / "truth.json").write_text(json.dumps({"generated": True, "cases": [case]}), encoding="utf-8")

    class DirectModel:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def ask(self, prompt, schema):
            return {
                "document": {
                    "vendor": "Acme Co", "customer": "", "invoice_number": "",
                    "invoice_date": "", "due_date": "", "currency": "", "po_number": "",
                },
                "line_items": [
                    {"description": "A", "qty": "2", "unit_price": "50.00",
                     "discount_pct": "", "net_amount": "200.00", "tax_amount": ""},
                ],
                "totals": {"net_total": "100.00", "total_tax": "0.00", "invoice_total": "100.00"},
            }

    doc = ParsedDocument("inv.pdf", "## Acme Co\n| 1 | A | 2 | 50.00 | 100.00 |",
                         [Table(case["tables"][0], page=1)], 1, {}, 0.5)
    report = evaluate(tmp_path, parser=lambda _: doc, model=DirectModel, mode="direct")
    summary = report["summary"]
    assert report["mode"] == "direct"
    assert summary["field_metrics"]["provenance"] == 0.0
    assert summary["accepted_cases"] == 1
    assert summary["silent_numeric_errors"] == 1
    assert summary["silent_numeric_error_rate"] == 1.0


def test_corruption_helpers_mutate_both_table_and_markdown():
    md = "| 1 | Widget | 2 | 100.00 | 180.00 |\n| 2 | Bracket | 3 | 50.00 | 150.00 |"
    table = Table([
        ["#", "Desc", "Qty", "Price", "Net"],
        ["1", "Widget", "2", "100.00", "180.00"],
        ["2", "Bracket", "3", "50.00", "150.00"],
    ])
    doc = ParsedDocument("inv.pdf", md, [table], 1, {}, 0.1)

    mutated = mutate_line_amount(doc, "150.00")
    assert mutated is not None
    assert mutated.tables[0].rows[2][4] == "250.00"
    assert "250.00" in mutated.markdown and "150.00" not in mutated.markdown

    dropped = drop_line_row(doc, "150.00")
    assert dropped is not None
    assert len(dropped.tables[0].rows) == 2
    assert "Bracket" not in dropped.markdown


def test_run_comparison_runs_both_modes_and_corruptions(tmp_path):
    (tmp_path / "inv.pdf").write_bytes(b"placeholder")
    doc = fixture_doc(
        "## Kedai Contoh Sdn Bhd\nBill to: Example Buyer Bhd\n"
        "| 1 | A-1 | Widget | 2 unit | 100.00 | 10% | 180.00 | SR | 14.40 |\n"
        "| 2 | A-2 | Bracket | 3 pcs | 50.00 | - | 150.00 | SR | 12.00 |\n"
    )
    doc.page_sizes = {1: (600.0, 800.0), 2: (600.0, 800.0)}
    doc.texts = [TextBlock("Kedai Contoh Sdn Bhd", 1, Box(10, 10, 100, 30, "TOPLEFT"))]
    case = {
        "id": "inv-1",
        "file": "inv.pdf",
        "doc_type": "invoice",
        "variant": "digital",
        "layout": "table-details",
        "tables": [t.rows for t in doc.tables],
        "fields": {
            "document.vendor": "Kedai Contoh Sdn Bhd",
            "totals.invoice_total": "1235.02",
        },
        "line_items": [
            {"qty": "2", "unit_price": "100.00", "net_amount": "180.00"},
            {"qty": "3", "unit_price": "50.00", "net_amount": "150.00"},
            {"qty": "4", "unit_price": "200.00", "net_amount": "800.00"},
            {"qty": "-1", "unit_price": "30.00", "net_amount": "-30.00"},
        ],
    }
    (tmp_path / "truth.json").write_text(json.dumps({"generated": True, "cases": [case]}), encoding="utf-8")

    # Hybrid runs 3 times (clean + 2 corruptions), Direct runs 3 times
    hybrid_answers = scripted(LABELS * 3)

    class CombinedFakeModel:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def ask(self, prompt, schema):
            if "line_items" in schema["properties"]:
                # Direct LLM blindly copies whatever amount is in markdown
                amt = "250.00" if "250.00" in prompt else "150.00"
                items = [
                    {"description": "Widget", "qty": "2", "unit_price": "100.00",
                     "discount_pct": "10", "net_amount": "180.00", "tax_amount": "14.40"},
                    {"description": "Installation", "qty": "4", "unit_price": "200.00",
                     "discount_pct": "", "net_amount": "800.00", "tax_amount": "48.00"},
                    {"description": "Credit", "qty": "-1", "unit_price": "30.00",
                     "discount_pct": "", "net_amount": "-30.00", "tax_amount": "-2.40"},
                ]
                if "Bracket" in prompt:
                    items.insert(1, {"description": "Bracket", "qty": "3", "unit_price": "50.00",
                                     "discount_pct": "", "net_amount": amt, "tax_amount": "12.00"})
                return {
                    "document": {
                        "vendor": "Kedai Contoh Sdn Bhd", "customer": "Example Buyer Bhd",
                        "invoice_number": "EX-001", "invoice_date": "1 Jan 2030",
                        "due_date": "", "currency": "MYR", "po_number": "",
                    },
                    "line_items": items,
                    "totals": {"net_total": "1100.00", "total_tax": "75.00", "invoice_total": "1235.02"},
                }
            return hybrid_answers(prompt, schema)

    report = run_comparison(tmp_path, parser=lambda _: doc, model_factory=CombinedFakeModel)
    assert report["clean"]["hybrid"]["summary"]["silent_numeric_error_rate"] == 0.0
    assert report["corrupted"]["hybrid"]["summary"]["cases"] == 2
    assert report["corrupted"]["hybrid"]["summary"]["catch_rate"] == 1.0
    assert report["corrupted"]["hybrid"]["summary"]["silent_error_rate"] == 0.0
    assert report["corrupted"]["direct"]["summary"]["catch_rate"] == 0.0
    assert report["corrupted"]["direct"]["summary"]["silent_error_rate"] == 1.0
