from ingest.scoring import score_fields, score_tables

TRUTH = [[["A", "2025"], ["x", "1,000"], ["y", ""]]]


def test_exact_match_ignores_commas():
    s = score_tables(TRUTH, [[["A", "2025"], ["x", "1000"], ["y", ""]]])
    assert (s.cells, s.cells_ok, s.nums, s.nums_found) == (5, 5, 2, 2)


def test_shifted_column_keeps_number_but_not_cell():
    s = score_tables(TRUTH, [[["A", "2025"], ["x", "", "1,000"], ["y", ""]]])
    assert (s.cells_ok, s.nums_found) == (4, 2)


def test_missing_table_scores_zero():
    s = score_tables(TRUTH, [])
    assert (s.cells, s.cells_ok, s.nums_found) == (5, 0, 0)


def test_each_predicted_table_is_used_once():
    table = [["A", "2025"], ["x", "1,000"], ["y", ""]]
    s = score_tables([table, table], [table])
    assert (s.cells, s.cells_ok) == (10, 5)


def test_score_fields_tracks_recall_precision_and_provenance():
    truth = {
        "document.vendor": "Acme Sdn Bhd",
        "document.invoice_number": "INV-001",
        "document.po_number": None,
        "totals.invoice_total": "1235.02",
    }
    form = {
        "document": {"vendor": "acme  sdn bhd", "invoice_number": None, "po_number": "PO-FAKE"},
        "totals": {"invoice_total": "1,235.02"},
    }
    score = score_fields(truth, form, boxed_ids={"document.vendor", "totals.invoice_total"})
    assert (score.expected, score.predicted, score.correct, score.with_box) == (3, 3, 2, 2)
    by_field = {m.field: m for m in score.matches}
    assert by_field["document.vendor"].matched is True
    assert by_field["document.invoice_number"].matched is False
    assert by_field["document.po_number"].matched is False  # false positive
    assert by_field["totals.invoice_total"].matched is True
