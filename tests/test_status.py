import json

import pytest
from invoice_fixture import LABELS, fixture_doc, scripted

from ingest import cli
from ingest.checks import check_document
from ingest.evaluate import evaluate
from ingest.llm import ModelError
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


class FakeModel:
    """Stands in for `LocalModel`: counts its starts and stops, and answers for `invoices`
    copies of the fixture invoice."""

    def __init__(self, invoices=1, fail_on_start=None, fail_on_ask=None):
        self.ask = scripted(LABELS * invoices)
        if fail_on_ask:
            def ask(prompt, schema):
                raise ModelError(fail_on_ask)
            self.ask = ask
        self.fail_on_start = fail_on_start
        self.built = self.running = self.stopped = 0

    def __call__(self):
        self.built += 1
        return self

    def __enter__(self):
        if self.fail_on_start:
            raise ModelError(self.fail_on_start)
        self.running += 1
        return self

    def __exit__(self, *exc_info):
        self.running -= 1
        self.stopped += 1


def test_invoice_is_checked_with_the_model():
    status, checks = check_document(fixture_doc(), "invoice", scripted(LABELS))
    assert status == "verified"
    assert len(checks) == 1 and "line_net" in {check.rule for check in checks[0]}


def test_invoice_without_a_model_is_unverified_with_the_reason():
    status, checks = check_document(fixture_doc(), "invoice")
    assert status == "unverified"
    [[check]] = checks
    assert (check.rule, check.status.value) == ("model", "unverified")
    assert "no model" in check.detail


def parse_invoice(tmp_path, monkeypatch, model):
    """Run `ingest parse --type invoice` and return the two JSON files written."""
    monkeypatch.setattr(cli, "parse_file", lambda path: fixture_doc())  # skip Docling
    monkeypatch.setattr(cli, "LocalModel", model)
    assert cli.main(["parse", "x.pdf", "--type", "invoice", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "x.md").read_text(encoding="utf-8") == fixture_doc().markdown
    return [json.loads((tmp_path / name).read_text(encoding="utf-8"))
            for name in ("x.json", "x.invoice.json")]


def test_parse_writes_the_standard_form(tmp_path, monkeypatch):
    model = FakeModel()
    written, form = parse_invoice(tmp_path, monkeypatch, model)
    assert (written["status"], form["status"]) == ("verified", "verified")
    assert written["checks"] == [form["checks"]]
    assert written["tables"]
    assert form["document"]["invoice_number"] == "EX-001"
    assert (model.built, model.stopped, model.running) == (1, 1, 0)


@pytest.mark.parametrize("failure", ["fail_on_start", "fail_on_ask"])
def test_parse_without_model_writes_unverified_with_reason(tmp_path, monkeypatch, capsys,
                                                           failure):
    (tmp_path / "x.invoice.json").write_text('{"status": "verified"}', encoding="utf-8")  # old
    model = FakeModel(**{failure: "not installed"})
    written, form = parse_invoice(tmp_path, monkeypatch, model)
    for output, checks in ((written, written["checks"][0]), (form, form["checks"])):
        assert output["status"] == "unverified"
        assert [(c["rule"], c["status"], c["detail"]) for c in checks] == [
            ("model", "unverified", "not installed")]
    assert form["line_items"] == [] and form["totals"]["invoice_total"] is None
    assert form["document"]["vendor"] is None
    assert "not installed" in capsys.readouterr().err
    assert model.running == 0


@pytest.mark.parametrize("extra", [["--type", "statement"], []])
def test_parse_starts_no_model_for_other_documents(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(cli, "parse_file", lambda path: doc([GOOD]))
    model = FakeModel()
    monkeypatch.setattr(cli, "LocalModel", model)
    assert cli.main(["parse", "x.pdf", "--out", str(tmp_path), *extra]) == 0
    assert model.built == 0
    assert not (tmp_path / "x.invoice.json").exists()


def dataset(tmp_path, *doc_types):
    cases = [{"id": f"case-{i}", "file": "x.pdf", "doc_type": doc_type, "variant": "digital",
              "tables": [GOOD.rows]} for i, doc_type in enumerate(doc_types)]
    (tmp_path / "truth.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    return tmp_path


def parser(path):
    return fixture_doc()


def test_evaluate_starts_one_model_for_all_invoices(tmp_path):
    model = FakeModel(invoices=2)
    report = evaluate(dataset(tmp_path, "invoice", "statement", "invoice"), parser, model)
    assert [case["status"] for case in report["cases"]][::2] == ["verified", "verified"]
    assert (model.built, model.stopped, model.running) == (1, 1, 0)
    assert report["summary"]["model_errors"] == 0


def test_evaluate_starts_no_model_for_statements(tmp_path):
    model = FakeModel()
    evaluate(dataset(tmp_path, "statement"), parser, model)
    assert model.built == 0


@pytest.mark.parametrize("failure,starts", [("fail_on_start", 1), ("fail_on_ask", 1)])
def test_evaluate_records_a_model_failure(tmp_path, failure, starts):
    model = FakeModel(**{failure: "not installed"})
    report = evaluate(dataset(tmp_path, "invoice", "invoice"), parser, model)
    assert [(c["status"], c["model_error"]) for c in report["cases"]] == [
        ("unverified", "not installed")] * 2
    assert report["summary"]["model_errors"] == 2
    assert report["summary"]["errors"] == 0
    assert (model.built, model.running) == (starts, 0)
