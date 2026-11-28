import json

import pypdfium2

from ingest.dataset import generate
from ingest.numbers import parse_number


def cases_for(tmp_path):
    data = json.loads(generate(tmp_path, seeds=(1,)).read_text(encoding="utf-8"))
    assert data["generated"] is True
    return data["cases"]


def test_generates_all_cases(tmp_path):
    cases = cases_for(tmp_path)
    assert {(c["doc_type"], c["variant"]) for c in cases} == {
        ("invoice", "digital"), ("invoice", "scan"), ("statement", "digital"), ("statement", "scan")}
    assert len(cases) == 6
    assert all((tmp_path / c["file"]).stat().st_size > 0 for c in cases)


def test_digital_has_text_layer_and_scan_does_not(tmp_path):
    for case in cases_for(tmp_path):
        document = pypdfium2.PdfDocument(tmp_path / case["file"])
        text = document[0].get_textpage().get_text_range()
        document.close()
        assert bool(text.strip()) == (case["variant"] == "digital")


def test_invoice_answers_add_up(tmp_path):
    case = next(c for c in cases_for(tmp_path) if c["doc_type"] == "invoice")
    rows = case["tables"][0]
    lines = [parse_number(r[-1]) for r in rows[1:-3]]
    sub, tax, total = (parse_number(r[-1]) for r in rows[-3:])
    assert sum(lines) == sub and sub + tax == total


def test_statement_answers_add_up(tmp_path):
    for case in (c for c in cases_for(tmp_path) if c["doc_type"] == "statement"):
        rows = case["tables"][0]
        totals = [i for i, r in enumerate(rows) if r[0].startswith("Total")]
        assert len(totals) == 3
        first, second, grand = totals
        for column in (2, 3):
            values = [parse_number(r[column]) for r in rows]
            assert sum(values[1:first]) == values[first]
            assert sum(values[first + 1:second]) == values[second]
            assert values[first] + values[second] == values[grand]
