from ingest.scoring import score_tables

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
