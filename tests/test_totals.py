from dataclasses import replace
from decimal import Decimal as D

import pytest
from invoice_fixture import LABELS, TABLES

from ingest.checks import CheckStatus
from ingest.invoice.items import Item, read_items
from ingest.invoice.labels import TableLabel
from ingest.invoice.totals import Totals, find_totals
from ingest.models import Table, source_of
from ingest.numbers import parse_number

ROWS = [(label, parse_number(value)) for label, value in TABLES[4].rows]
ITEMS = read_items(TABLES, LABELS).items
TAXES = [D("24.00"), D("51.00")]


def one_item(net="100", tax=None, qty="1", price=None):
    return [Item(None, None, "Widget", None, None, None, D(qty), D(price or net), None, D(net),
                 None if tax is None else D(tax), (0, 1))]


def rows_of(*values):
    return [("x", None if value is None else D(value)) for value in values]


def bump(rows, index, by):
    return [(label, value + by if i == index else value)
            for i, (label, value) in enumerate(rows)]


def statuses(checks):
    return {check.rule: check.status for check in checks}


def all_passed(checks):
    return bool(checks) and all(check.status is CheckStatus.PASSED for check in checks)


def test_fixture_totals_chain_passes():
    totals, checks = find_totals(ROWS, ITEMS, TAXES)
    assert {c.status for c in checks} == {CheckStatus.PASSED}
    assert (totals.gross, totals.discounts) == (D("1120.00"), D("-20.00"))
    assert (totals.net_total, totals.total_tax, totals.rounding) == (
        D("1100.00"), D("75.00"), D("0.02"))
    assert totals.charges == [("Freight", D("50.00")), ("Insurance", D("10.00"))]
    assert (totals.invoice_total, totals.deposit, totals.balance_due) == (
        D("1235.02"), D("-200.00"), D("1035.02"))
    assert statuses(checks) == dict.fromkeys(
        ["net_total", "gross", "tax_total", "invoice_total", "balance_due"], CheckStatus.PASSED)


def test_labels_do_not_matter():
    got = find_totals([("x", v) for _, v in ROWS], ITEMS, TAXES)[0]
    assert got.invoice_total == D("1235.02")


def test_without_a_tax_summary_the_item_taxes_are_used():
    totals, checks = find_totals(ROWS, ITEMS, [])
    # the fixture's item taxes add to 72.00; the other 3.00 is tax on the charges
    assert totals.total_tax is None and statuses(checks)["tax_total"] is CheckStatus.UNVERIFIED
    totals, checks = find_totals(rows_of("100", "8", "108"), one_item(tax="8"), [])
    assert totals.total_tax == D("8") and all_passed(checks)


@pytest.mark.parametrize("index", range(10))
def test_changing_any_total_is_never_all_passed(index):
    _, checks = find_totals(bump(ROWS, index, D("1.00")), ITEMS, TAXES)
    assert any(c.status is not CheckStatus.PASSED for c in checks)


def test_totals_under_items():
    rows = [("Subtotal", D("100")), ("SST 8%", D("8")), ("Grand Total", D("108"))]
    totals, checks = find_totals(rows, one_item(), [])
    assert (totals.net_total, totals.total_tax, totals.invoice_total) == (D("100"), D("8"), D("108"))
    assert totals.charges == [] and all_passed(checks)


def test_totals_read_from_under_the_items():
    table = Table([["Description", "Qty", "Price", "Amount"], ["Bolt", "2", "50.00", "100.00"],
                   ["Subtotal", "", "", "100.00"], ["SST 8%", "", "", "8.00"],
                   ["Grand Total", "", "", "108.00"]])
    columns = dict(enumerate(["description", "quantity", "unit_price", "net_amount"]))
    label = TableLabel("line_items", columns,
                       ["column_header", "item", "other", "other", "other"], {})
    got = read_items([table], [label])
    totals, checks = find_totals(got.trailing, got.items, [], got.trailing_sources)
    assert totals.invoice_total == D("108.00") and all_passed(checks)
    assert (totals.sources["invoice_total"].row, totals.sources["invoice_total"].column) == (4, 3)


def test_every_total_keeps_where_it_was_read():
    sources = [source_of(TABLES, 4, row, 1) for row in range(10)]
    totals, _ = find_totals(ROWS, ITEMS, TAXES, sources)
    assert {name: source.row for name, source in totals.sources.items()} == {
        "gross": 0, "discounts": 1, "net_total": 2, "total_tax": 5, "rounding": 6,
        "invoice_total": 7, "deposit": 8, "balance_due": 9}
    assert [source.row for source in totals.charge_sources] == [3, 4]


def test_a_deposit_summed_from_two_rows_has_no_single_source():
    rows = rows_of("100", "8", "108", "-20", "-30", "58")
    sources = [source_of(TABLES, 4, row, 1) for row in range(6)]
    totals, checks = find_totals(rows, one_item(), [], sources)
    assert (totals.deposit, totals.balance_due) == (D("-50"), D("58")) and all_passed(checks)
    assert "deposit" not in totals.sources and totals.sources["balance_due"].row == 5


def test_checks_name_the_row_they_are_about():
    _, checks = find_totals(ROWS, ITEMS, TAXES)
    assert {check.rule: check.row for check in checks} == {
        "net_total": 2, "gross": 0, "tax_total": 5, "invoice_total": 7, "balance_due": 9}


def test_checks_list_the_figures_they_used():
    sources = [source_of(TABLES, 4, row, 1) for row in range(10)]
    tax_sources = [source_of(TABLES, 3, row, 4) for row in (1, 2)]
    _, checks = find_totals(ROWS, ITEMS, TAXES, sources, tax_sources)
    used = {c.rule: {(s.table, s.row, s.column) for s in c.figures} for c in checks}
    nets = {item.sources["net_amount"] for item in ITEMS}
    assert used["net_total"] == {(s.table, s.row, s.column) for s in nets} | {(4, 2, 1)}
    assert used["tax_total"] == {(4, 5, 1), (3, 1, 4), (3, 2, 4)}
    assert used["invoice_total"] == {(4, row, 1) for row in range(2, 8)}
    assert used["balance_due"] == {(4, 7, 1), (4, 8, 1), (4, 9, 1)}


def test_a_check_that_could_not_run_lists_what_it_looked_at():
    sources = [source_of(TABLES, 4, row, 1) for row in range(3)]
    _, checks = find_totals(rows_of("100", None, "109"), one_item(), [], sources)
    used = {c.rule: {s.row for s in c.figures} for c in checks}
    assert used == {"invoice_total": {0, 2}, "blank_total": {1}}  | {"net_total": {0}}


def test_no_rows_is_unverified():
    totals, checks = find_totals([], ITEMS, TAXES)
    assert totals == Totals()
    assert statuses(checks) == {"net_total": CheckStatus.UNVERIFIED}


@pytest.mark.parametrize("items", [[], one_item() + [replace(one_item()[0], net_amount=None)]])
def test_without_every_net_amount_nothing_is_confirmed(items):
    totals, checks = find_totals(rows_of("0", "100", "108"), items, [])
    assert totals == Totals()
    assert statuses(checks) == {"net_total": CheckStatus.UNVERIFIED}


def test_a_total_that_does_not_add_up_is_unverified():
    totals, checks = find_totals(rows_of("100", "8", "109"), one_item(), [])
    assert totals.net_total == D("100") and totals.invoice_total is None
    assert statuses(checks)["invoice_total"] is CheckStatus.UNVERIFIED


def test_the_net_total_alone_is_not_an_invoice_total():
    totals, checks = find_totals(rows_of("100"), one_item(), [])
    assert totals.invoice_total is None and not all_passed(checks)


def test_an_invoice_total_equal_to_the_net_total():
    totals, checks = find_totals(rows_of("100", "100", "-20", "80"), one_item(), [])
    assert (totals.invoice_total, totals.deposit, totals.balance_due) == (
        D("100"), D("-20"), D("80"))
    assert all_passed(checks)


def test_tax_missing_from_the_totals_is_unverified():
    _, checks = find_totals(rows_of("100", "100"), one_item(), [D("8")])
    assert statuses(checks)["tax_total"] is CheckStatus.UNVERIFIED


def test_a_blank_value_is_unverified():
    rows = rows_of("100", "8", None, "108")
    totals, checks = find_totals(rows, one_item(), [])
    assert totals.invoice_total == D("108")
    assert [(c.rule, c.status, c.row) for c in checks if c.status is not CheckStatus.PASSED] == [
        ("blank_total", CheckStatus.UNVERIFIED, 2)]


@pytest.mark.parametrize("rows,rule", [
    (rows_of("120", None, "100", "8", "108"), "gross"),
    (rows_of("100", "8", "108", None, "88"), "balance_due"),
])
def test_a_sum_with_a_blank_value_is_unverified_not_failed(rows, rule):
    _, checks = find_totals(rows, one_item(qty="1", price="120"), [])
    assert statuses(checks)[rule] is CheckStatus.UNVERIFIED
    assert CheckStatus.FAILED not in statuses(checks).values()


def test_one_row_before_the_net_total_is_unverified():
    totals, checks = find_totals(rows_of("120", "100", "8", "108"), one_item(), [])
    assert totals.gross is None and statuses(checks)["gross"] is CheckStatus.UNVERIFIED


def test_gross_without_the_item_prices_is_unverified():
    items = [replace(one_item()[0], unit_price=None)]
    _, checks = find_totals(rows_of("120", "-20", "100", "8", "108"), items, [])
    assert statuses(checks)["gross"] is CheckStatus.UNVERIFIED


def test_a_zero_discount_does_not_make_the_gross_the_net_total():
    rows = rows_of("100", "0", "100", "6", "106")
    sources = [source_of(TABLES, 4, row, 1) for row in range(5)]
    totals, checks = find_totals(rows, one_item(), [D("6")], sources)
    assert (totals.gross, totals.discounts, totals.invoice_total) == (D("100"), D("0"), D("106"))
    assert totals.sources["net_total"].row == 2 and all_passed(checks)


def test_a_rounding_row_alone_is_not_called_tax():
    totals, checks = find_totals(rows_of("100", "0.02", "100.02"), one_item(), [])
    assert (totals.total_tax, totals.rounding) == (None, D("0.02")) and all_passed(checks)


def test_a_zero_tax_does_not_take_the_rounding_row():
    totals, _ = find_totals(rows_of("100", "0.02", "0.00", "100.02"), one_item(), [D("0")])
    assert (totals.total_tax, totals.rounding) == (D("0.00"), None)
    assert totals.charges == [("x", D("0.02"))]


def test_a_blank_balance_does_not_make_the_deposit_the_balance():
    totals, _ = find_totals(rows_of("100", "8", "108", "-20", None), one_item(), [])
    assert totals.invoice_total == D("108")
    assert (totals.deposit, totals.balance_due) == (None, None)


def test_a_zero_discount_without_tax_figures():
    totals, checks = find_totals(rows_of("100", "0", "100", "8", "108"), one_item(), [])
    assert (totals.gross, totals.discounts, totals.total_tax) == (D("100"), D("0"), D("8"))
    assert (totals.invoice_total, totals.deposit, totals.balance_due) == (D("108"), None, None)
    assert all_passed(checks)


def test_an_amount_added_after_the_invoice_total_is_not_a_confirmed_deposit():
    _, checks = find_totals(rows_of("100", "8", "108", "2", "110"), one_item(), [])
    assert statuses(checks)["balance_due"] is CheckStatus.UNVERIFIED
