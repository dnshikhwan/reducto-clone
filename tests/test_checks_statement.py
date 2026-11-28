"""The paddle_* fixtures are real PaddleOCR-VL output from the GTX 1060 test."""
from pathlib import Path

import pytest

from ingest.checks import CheckStatus, check_statement, table_status
from ingest.models import Table
from ingest.otsl import parse_otsl

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return Table(parse_otsl((FIXTURES / f"{name}.otsl.txt").read_text(encoding="utf-8")))


def status(table):
    return table_status(check_statement(table))


def edit(table, row, column, value):
    rows = [list(r) for r in table.rows]
    rows[row][column] = value
    return Table(rows)


def failed_columns(table):
    return {r.column for r in check_statement(table) if r.status is CheckStatus.FAILED}


def test_parse_otsl_keeps_empty_cells():
    assert parse_otsl("<fcel>a<ecel><fcel>1<nl><lcel><ucel><xcel><nl>") == [["a", "", "1"], ["", "", ""]]


def test_correct_output_passes():
    assert status(load("paddle_correct")) is CheckStatus.PASSED


@pytest.mark.parametrize("name", ["paddle_dropped_one", "paddle_dropped_column"])
def test_catches_recorded_silent_drop(name):
    assert failed_columns(load(name)) == {2, 3}


def test_catches_every_single_dropped_value():
    t = load("paddle_correct")
    for r in range(1, len(t.rows) - 1):
        for c in (2, 3):
            assert failed_columns(edit(t, r, c, "")) == {c}, (r, c)


def test_catches_every_dropped_row():
    t = load("paddle_correct")
    for r in range(1, len(t.rows) - 1):
        assert status(Table(t.rows[:r] + t.rows[r + 1:])) is CheckStatus.FAILED, r


def test_dropped_total_is_unverified():
    t = load("paddle_correct")
    for c in (2, 3):
        assert status(edit(t, len(t.rows) - 1, c, "")) is CheckStatus.UNVERIFIED


def test_lost_total_row_is_unverified():
    assert status(Table(load("paddle_correct").rows[:-1])) is CheckStatus.UNVERIFIED


SUBTOTALS = Table([["", "2025"], ["a", "10"], ["b", "20"], ["Total non-current", "30"],
                   ["c", "5"], ["d", "-"], ["Total current", "5"], ["Total assets", "35"]])


def test_subtotals_and_grand_total():
    assert status(SUBTOTALS) is CheckStatus.PASSED
    assert status(edit(SUBTOTALS, 4, 1, "")) is CheckStatus.FAILED


def test_grand_total_that_lost_label_and_figure_is_not_passed():
    # seen from Docling on a scan: the final row comes back blank
    t = edit(edit(SUBTOTALS, 7, 0, ""), 7, 1, "")
    assert status(t) is CheckStatus.UNVERIFIED


def test_second_header_row_is_not_a_value():
    t = Table([["", "2025"], ["", "RM'000"], ["a", "10"], ["b", "20"], ["Jumlah", "30"]])
    assert status(t) is CheckStatus.PASSED


def test_note_column_is_not_summed():
    t = Table([["", "Note", "2025"], ["a", "4", "10"], ["b", "5", "20"], ["Total", "", "30"]])
    assert [r.column for r in check_statement(t)] == [2]


def test_garbled_value_fails():
    assert status(edit(load("paddle_correct"), 3, 2, "4G,642")) is CheckStatus.FAILED


def test_known_limit_drop_within_tolerance_passes():
    t = Table([["", "2025"], ["a", "100"], ["b", "2"], ["Total", "102"]])
    assert status(edit(t, 2, 1, "")) is CheckStatus.PASSED


def test_table_without_results_is_unverified():
    assert status(Table([["Name", "Address"], ["a", "b"]])) is CheckStatus.UNVERIFIED
    assert status(Table([])) is CheckStatus.UNVERIFIED


BALANCE_SHEET = Table([
    ["", "2025"],
    ["Plant", "60"], ["Total non-current assets", "60"],
    ["Cash", "40"], ["Total current assets", "40"],
    ["Total assets", "100"],
    ["Share capital", "30"], ["Total equity", "30"],
    ["Loans", "50"], ["Total non-current liabilities", "50"],
    ["Payables", "20"], ["Total current liabilities", "20"],
    ["Total liabilities", "70"],
    ["Total equity and liabilities", "100"],
])


def test_full_balance_sheet_with_two_grand_totals_passes():
    assert status(BALANCE_SHEET) is CheckStatus.PASSED
    assert status(edit(BALANCE_SHEET, 10, 1, "")) is CheckStatus.FAILED
    assert status(edit(BALANCE_SHEET, 13, 1, "90")) is CheckStatus.FAILED


def test_numeric_column_with_lost_total_and_unknown_heading_is_not_passed():
    t = Table([["", "Group", "Company"], ["a", "10", "5"], ["b", "20", "5"], ["Total", "30", ""]])
    assert status(t) is CheckStatus.UNVERIFIED
