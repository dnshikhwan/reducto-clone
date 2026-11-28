import pytest

from ingest.checks import CheckStatus, check_invoice, table_status
from ingest.models import Table

T = Table([["No", "Description", "Qty", "Unit Price (RM)", "Amount (RM)"],
           ["1", "Kertas A4", "2", "10.00", "20.00"], ["2", "Toner", "1", "150.00", "150.00"],
           ["3", "Cable", "3", "10.00", "30.00"], ["", "Subtotal", "", "", "200.00"],
           ["", "SST 8%", "", "", "16.00"], ["", "Grand Total", "", "", "216.00"]])


def status(table):
    return table_status(check_invoice(table))


def edit(table, row, column, value):
    rows = [list(r) for r in table.rows]
    rows[row][column] = value
    return Table(rows)


def test_correct_invoice_passes():
    assert status(T) is CheckStatus.PASSED
    assert [r.rule for r in check_invoice(T)] == ["lines_subtotal", "grand_total"]


@pytest.mark.parametrize("row", [1, 2, 3, 5])
def test_catches_dropped_amount(row):
    assert status(edit(T, row, 4, "")) is CheckStatus.FAILED


@pytest.mark.parametrize("row", [1, 2, 3, 5])
def test_catches_dropped_row(row):
    assert status(Table(T.rows[:row] + T.rows[row + 1:])) is CheckStatus.FAILED


@pytest.mark.parametrize("row", [4, 6])
def test_dropped_stated_total_is_not_passed(row):
    assert status(edit(T, row, 4, "")) is CheckStatus.UNVERIFIED


@pytest.mark.parametrize("sign", ["20.00", "-20.00", "(20.00)"])
def test_discount_is_subtracted(sign):
    t = Table(T.rows[:5] + [["", "Diskaun", "", "", sign], ["", "Total", "", "", "180.00"]])
    assert status(t) is CheckStatus.PASSED


def test_without_subtotal_row_grand_total_is_checked_against_lines():
    t = Table(T.rows[:4] + T.rows[5:])
    assert status(t) is CheckStatus.PASSED
    assert status(edit(t, 1, 4, "")) is CheckStatus.FAILED


def test_item_names_starting_with_tax_or_total_are_lines():
    t = Table([["Description", "Amount"], ["Total station survey kit", "100.00"],
               ["Tax advisory services", "50.00"], ["Subtotal", "150.00"], ["Total", "150.00"]])
    assert status(t) is CheckStatus.PASSED


def test_unreadable_amount_fails():
    assert status(edit(T, 2, 4, "15O.00")) is CheckStatus.FAILED


def test_table_without_totals_is_unverified():
    assert status(Table(T.rows[:4])) is CheckStatus.UNVERIFIED
    assert status(Table([])) is CheckStatus.UNVERIFIED
