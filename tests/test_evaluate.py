from ingest.evaluate import evaluate
from ingest.models import ParsedDocument, Table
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
