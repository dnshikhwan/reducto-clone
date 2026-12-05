import json

from invoice_fixture import LABELS, fixture_doc, scripted

from ingest.evaluate import evaluate
from ingest.models import Box, ParsedDocument, Table, TextBlock
from ingest.parse import ParseError


def test_failed_case_counts_against_accuracy(tiny_dataset):
    def broken(path):
        raise ParseError(f"{path.name}: boom")

    report = evaluate(tiny_dataset, parser=broken)
    assert report["summary"]["errors"] == 1
    assert report["summary"]["cell_accuracy"] == 0
    assert report["cases"][0]["error"] == "one.pdf: boom"


def test_summary_is_split_by_variant(tiny_dataset):
    table = Table([["", "2025"], ["a", "11"], ["b", "19"], ["Total", "30"]])
    report = evaluate(tiny_dataset, parser=lambda path: ParsedDocument(
        path.name, "", [table], 2, {}, 5.0))
    summary = report["summary"]
    assert (summary["cell_accuracy"], summary["number_recall"], summary["seconds_per_page"]) == (1, 1, 2.5)
    assert summary["by_variant"]["digital"]["cell_accuracy"] == 1


def test_report_says_what_was_measured(tiny_dataset):
    table = Table([["", "2025"], ["a", "11"], ["b", "19"], ["Total", "30"]])
    report = evaluate(tiny_dataset, parser=lambda path: ParsedDocument(
        path.name, "", [table], 1, {}, 1.0))
    assert report["dataset"] == tiny_dataset.name and report["generated"] is False


def test_evaluate_scores_fields_and_by_layout(tmp_path):
    (tmp_path / "inv.pdf").write_bytes(b"placeholder")
    case = {
        "id": "inv-1",
        "file": "inv.pdf",
        "doc_type": "invoice",
        "variant": "digital",
        "layout": "table-details",
        "tables": [t.rows for t in fixture_doc().tables],
        "fields": {
            "document.invoice_number": "EX-001",
            "document.vendor": "Kedai Contoh Sdn Bhd",
            "document.po_number": None,
            "totals.invoice_total": "1235.02",
        },
    }
    (tmp_path / "truth.json").write_text(json.dumps({"generated": True, "cases": [case]}), encoding="utf-8")

    class OneModel:
        def __enter__(self):
            self.ask = scripted(LABELS)
            return self

        def __exit__(self, *exc):
            pass

    doc = fixture_doc()
    doc.page_sizes = {1: (600.0, 800.0), 2: (600.0, 800.0)}
    doc.texts = [TextBlock("Kedai Contoh Sdn Bhd", 1, Box(10, 10, 100, 30, "TOPLEFT"))]
    report = evaluate(tmp_path, parser=lambda path: doc, model=OneModel)

    fm = report["summary"]["field_metrics"]
    assert (fm["expected"], fm["predicted"], fm["correct"]) == (3, 3, 3)
    assert fm["recall"] == 1.0 and fm["precision"] == 1.0 and fm["f1"] == 1.0
    assert "table-details" in report["summary"]["by_layout"]
    assert report["cases"][0]["field_score"]["correct"] == 3
