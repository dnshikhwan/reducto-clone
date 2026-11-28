import json

import pytest

from ingest import cli
from ingest.checks import check_document
from ingest.evaluate import evaluate
from ingest.models import ParsedDocument, Table


def doc(tables):
    return ParsedDocument("x.pdf", "", tables, 1, {}, 0.0)


GOOD = Table([["", "2025"], ["a", "10"], ["b", "20"], ["Total", "30"]])
BAD = Table([["", "2025"], ["a", "10"], ["b", ""], ["Total", "30"]])


@pytest.mark.parametrize("tables,expected", [
    ([GOOD], "verified"), ([GOOD, BAD], "low_confidence"), ([], "unverified"),
    ([GOOD, Table([["Name"], ["x"]])], "unverified")])
def test_document_status(tables, expected):
    assert check_document(doc(tables), "statement")[0] == expected


def test_report_counts_verified_but_wrong(tiny_dataset):
    report = evaluate(tiny_dataset, parser=lambda path: doc([GOOD]))
    assert report["summary"]["statuses"] == {"verified": 1, "unverified": 0, "low_confidence": 0}
    assert report["summary"]["verified_but_wrong"] == 1.0
    assert report["cases"][0]["status"] == "verified"


def test_report_has_no_wrong_rate_when_nothing_is_verified(tiny_dataset):
    report = evaluate(tiny_dataset, parser=lambda path: doc([BAD]))
    assert report["summary"]["verified_but_wrong"] is None


@pytest.mark.parametrize("extra,status,checked", [
    (["--type", "statement"], "low_confidence", 1), ([], "unverified", 0)])
def test_parse_writes_status(tmp_path, monkeypatch, extra, status, checked):
    monkeypatch.setattr(cli, "parse_file", lambda path: doc([BAD]))  # skip Docling
    assert cli.main(["parse", "x.pdf", "--out", str(tmp_path), *extra]) == 0
    written = json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))
    assert (written["status"], len(written["checks"])) == (status, checked)
