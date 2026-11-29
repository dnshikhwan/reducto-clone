import re
from dataclasses import replace
from decimal import Decimal as D

import pytest
from invoice_fixture import LABELS, TABLES

from ingest.checks import CheckStatus
from ingest.invoice.labels import TableLabel
from ingest.invoice.verify import TaxRow, verify_invoice
from ingest.llm import LocalModel
from ingest.models import Box, Source, Table
from ingest.numbers import parse_number

FIGURE_MEANINGS = ("quantity", "unit_price", "discount_percent", "net_amount", "tax_amount")
HEADER = ["No", "Description", "Qty", "Unit Price", "Amount"]
MEANINGS = ["line_number", "description", "quantity", "unit_price", "net_amount"]


def edit(tables, table, row, column, text):
    rows = [list(cells) for cells in tables[table].rows]
    rows[row][column] = text
    return [replace(t, rows=rows) if i == table else t for i, t in enumerate(tables)]


def with_rows(tables, table, rows):
    return [replace(t, rows=rows) if i == table else t for i, t in enumerate(tables)]


def figure_cells(tables, labels):
    """Every cell holding a quantity, price, discount, money or rate."""
    for t, (table, label) in enumerate(zip(tables, labels)):
        for r, row in enumerate(table.rows):
            if label.role == "line_items":
                if label.rows[r] == "column_header":
                    continue
                if len(set(row)) == 1:  # one cell across the row
                    if re.search(r"\d", row[0]):
                        yield t, r, 0
                    continue
                for c, meaning in label.columns.items():
                    if meaning in FIGURE_MEANINGS and row[c] and re.search(r"\d|^-$", row[c]):
                        yield t, r, c
            elif label.role == "tax_summary" and r:
                yield from ((t, r, c) for c in (2, 3, 4))
            elif label.role == "totals":
                yield t, r, 1


def bumped(text):
    """The text with 1 added to its last number, keeping its format."""
    if text == "-":
        return "1%"
    match = list(re.finditer(r"\d[\d,]*(\.\d+)?", text))[-1]
    old = match.group()
    places = len(old.partition(".")[2])
    new = D(old.replace(",", "")) + 1
    written = f"{new:,.{places}f}" if "," in old or new >= 1000 else f"{new:.{places}f}"
    return text[:match.start()] + written + text[match.end():]


def bump_cell(tables, table, row, column):
    cells = tables[table].rows[row]
    if len(set(cells)) == 1:  # Docling repeats a spanning cell in every column
        rows = [list(r) for r in tables[table].rows]
        rows[row] = [bumped(cells[0])] * len(cells)
        return with_rows(tables, table, rows)
    return edit(tables, table, row, column, bumped(cells[column]))


def cells(check):
    return {(s.table, s.row, s.column) for s in check.figures}


def checks_of(result, rule):
    return [check for check in result.checks if check.rule == rule]


def unconfirmed_cells(result):
    return {(s.table, s.row, s.column) for s in result.unconfirmed_sources}


def outcome(result, cell):
    """What the dashboard shows for a figure."""
    used = [check.status for check in result.checks if cell in cells(check)]
    if CheckStatus.FAILED in used:
        return "failed"
    if CheckStatus.PASSED in used and cell not in unconfirmed_cells(result):
        return "passed"
    return "not checked"


def one_table(*rows, kinds=None, header=HEADER, meanings=MEANINGS):
    """An invoice that is one item table, with its totals under the items."""
    kinds = kinds or ["item"] + ["other"] * (len(rows) - 1)
    label = TableLabel("line_items", dict(enumerate(meanings)), ["column_header", *kinds], {})
    return verify_invoice([Table([header, *rows])], [label])


SIMPLE = (["1", "Bolt", "2", "50.00", "100.00"],
          ["", "Subtotal", "", "", "100.00"],
          ["", "SST 8%", "", "", "8.00"],
          ["", "Total", "", "", "108.00"])


def test_bumping_keeps_the_format():
    assert [bumped(t) for t in ("(1) pcs", "1,120.00", "10%", "-", "999.50", "(30.00)")] == [
        "(2) pcs", "1,121.00", "11%", "1%", "1,000.50", "(31.00)"]


def test_fixture_is_verified():
    result = verify_invoice(TABLES, LABELS)
    assert [c for c in result.checks if c.status is not CheckStatus.PASSED] == []
    assert result.status == "verified"
    assert result.unconfirmed == [] and result.unconfirmed_sources == []
    assert len(result.items.items) == 4
    assert result.totals.balance_due == D("1035.02")
    assert [(r.code, r.taxable, r.rate, r.tax) for r in result.tax_summary] == [
        ("SR", D("300.00"), D("8"), D("24.00")), ("SV", D("850.00"), D("6"), D("51.00"))]
    assert isinstance(result.tax_summary[0], TaxRow)
    assert result.tax_summary[1].sources["rate"] == Source(2, 3, 2, 3, None)
    assert {c.rule for c in result.checks} == {
        "line_net", "line_tax", "section_subtotal", "line_numbers", "net_total", "gross",
        "tax_total", "invoice_total", "balance_due", "tax_taxable", "tax_rate"}


@pytest.mark.parametrize("table,row,column", list(figure_cells(TABLES, LABELS)))
def test_changing_any_figure_is_not_verified(table, row, column):
    changed = bump_cell(TABLES, table, row, column)
    assert verify_invoice(changed, LABELS).status != "verified"


@pytest.mark.parametrize("table,row", [(0, 2), (0, 3), (1, 2), (1, 3)])
def test_removing_any_line_is_not_verified(table, row):
    rows = [r for i, r in enumerate(TABLES[table].rows) if i != row]
    kinds = [k for i, k in enumerate(LABELS[table].rows) if i != row]
    labels = [replace(l, rows=kinds) if i == table else l for i, l in enumerate(LABELS)]
    assert verify_invoice(with_rows(TABLES, table, rows), labels).status != "verified"


# Not caught: a rounding row within the tolerance (6), and the invoice total (7) or the
# balance due (9), without which the rows left still add up as a whole invoice.
@pytest.mark.parametrize("row", [0, 1, 2, 3, 4, 5, 8])
def test_removing_a_totals_row_the_sums_need_is_not_verified(row):
    rows = [r for i, r in enumerate(TABLES[4].rows) if i != row]
    assert verify_invoice(with_rows(TABLES, 4, rows), LABELS).status != "verified"


def test_without_totals_is_unverified():
    result = verify_invoice(TABLES[:4], LABELS[:4])
    assert result.status == "unverified"
    assert checks_of(result, "net_total")[0].status is CheckStatus.UNVERIFIED


def test_tax_inclusive_prices_are_not_verified():
    # the net total already includes the tax, so net plus tax does not rebuild the total
    inclusive = Table([["Net", "1,100.00"], ["Total tax", "75.00"], ["TOTAL", "1,100.00"]])
    result = verify_invoice([*TABLES[:4], inclusive], LABELS)
    assert result.status != "verified"
    result = one_table(["1", "Bolt", "2", "54.00", "108.00"], ["", "SST 8%", "", "", "8.00"],
                       ["", "Total", "", "", "108.00"])
    assert result.status != "verified"


def test_no_item_table_is_unverified():
    result = verify_invoice(TABLES[2:], LABELS[2:])
    assert result.status == "unverified" and result.items.items == []
    assert verify_invoice([], []).status == "unverified"


def test_totals_under_the_items_are_verified():
    result = one_table(*SIMPLE)
    assert (result.status, result.unconfirmed) == ("verified", [])
    assert result.totals.invoice_total == D("108.00")


def test_every_figure_of_the_fixture_is_in_a_passing_check():
    result = verify_invoice(TABLES, LABELS)
    for cell in figure_cells(TABLES, LABELS):
        assert outcome(result, cell) == "passed", cell


def test_each_check_lists_the_cells_it_used():
    result = verify_invoice(TABLES, LABELS)
    nets = {(0, 2, 6), (0, 3, 6), (1, 2, 6), (1, 3, 6)}
    lines = [(0, 2), (0, 3), (1, 2), (1, 3)]

    def only(rule):
        [check] = checks_of(result, rule)
        return cells(check)

    def each(rule):
        return [cells(check) for check in checks_of(result, rule)]

    assert each("line_net") == [{(t, r, c) for c in (3, 4, 5, 6)} for t, r in lines]
    assert each("line_tax") == [
        {(0, 2, 6), (0, 2, 8), (3, 1, 3)}, {(0, 3, 6), (0, 3, 8), (3, 1, 3)},
        {(1, 2, 6), (1, 2, 8), (3, 2, 3)}, {(1, 3, 6), (1, 3, 8), (3, 1, 3)}]
    assert each("section_subtotal") == [
        {(0, 2, 6), (0, 3, 6), (0, 4, 0)}, {(1, 2, 6), (1, 3, 6), (1, 4, 6)}]
    assert only("line_numbers") == {(t, r, 0) for t, r in lines}
    assert only("net_total") == nets | {(4, 2, 1)}
    assert only("gross") == {(t, r, c) for t, r in lines for c in (3, 4)} | {
        (4, 0, 1), (4, 1, 1), (4, 2, 1)}
    assert only("tax_total") == {(4, 5, 1), (3, 1, 4), (3, 2, 4)}
    assert only("invoice_total") == {(4, r, 1) for r in range(2, 8)}
    assert only("balance_due") == {(4, 7, 1), (4, 8, 1), (4, 9, 1)}
    assert each("tax_taxable") == [
        {(3, 1, 2), (0, 2, 6), (0, 3, 6), (1, 3, 6)},
        {(3, 2, 2), (1, 2, 6), (4, 3, 1)}]  # with the freight taxed at that code
    assert each("tax_rate") == [{(3, r, c) for c in (2, 3, 4)} for r in (1, 2)]


def test_a_check_names_the_cell_of_the_figure_it_is_about():
    result = verify_invoice(TABLES, LABELS)

    def where(rule):
        return [(c.table, c.row, c.column) for c in checks_of(result, rule)]

    assert where("line_net")[0] == (0, 2, 6)
    assert where("line_tax")[0] == (0, 2, 8)
    assert where("section_subtotal") == [(0, 4, 0), (1, 4, 6)]
    assert where("net_total") == [(4, 2, 1)]
    assert where("invoice_total") == [(4, 7, 1)]
    assert where("tax_taxable") == [(3, 1, 2), (3, 2, 2)]
    assert where("tax_rate") == [(3, 1, 4), (3, 2, 4)]


def test_figure_links_carry_the_page_and_box():
    boxes = [[Box(c, r, c + 1, r + 1, "TOPLEFT") for c in range(9)] for r in range(5)]
    tables = [TABLES[0], replace(TABLES[1], cell_boxes=boxes), *TABLES[2:]]
    result = verify_invoice(tables, LABELS)
    figures = checks_of(result, "line_net")[2].figures
    assert Source(2, 1, 2, 6, Box(6, 2, 7, 3, "TOPLEFT")) in figures


def test_a_wrong_figure_fails_the_checks_that_use_it_and_no_others():
    result = verify_invoice(edit(TABLES, 0, 2, 3, "3 unit"), LABELS)
    assert result.status == "low_confidence"
    assert outcome(result, (0, 2, 3)) == "failed"
    assert outcome(result, (0, 2, 4)) == "failed"  # which of them is wrong is not known
    assert outcome(result, (3, 1, 4)) == "passed"


def test_figures_no_check_could_confirm_are_listed_with_their_cells():
    # without a totals table, every figure left is still confirmed by another check
    result = verify_invoice(TABLES[:4], LABELS[:4])
    assert unconfirmed_cells(result) == set()
    result = verify_invoice(edit(TABLES, 4, 7, 1, "1,300.00"), LABELS)
    assert {(4, 7, 1), (4, 8, 1), (4, 9, 1)} <= unconfirmed_cells(result)
    assert outcome(result, (4, 7, 1)) == "not checked"
    assert len(result.unconfirmed) == len(result.unconfirmed_sources)
    assert any("1,300.00" in text for text in result.unconfirmed)


def test_every_figure_is_either_confirmed_by_a_passing_check_or_listed():
    for cell in figure_cells(TABLES, LABELS):
        result = verify_invoice(bump_cell(TABLES, *cell), LABELS)
        for other in figure_cells(TABLES, LABELS):
            passing = any(other in cells(c) for c in result.checks
                          if c.status is CheckStatus.PASSED)
            assert passing or other in unconfirmed_cells(result), (cell, other)


def test_a_gap_in_the_line_numbers_fails():
    result = verify_invoice(edit(TABLES, 1, 2, 0, "9"), LABELS)
    assert result.status == "low_confidence"
    assert checks_of(result, "line_numbers")[0].status is CheckStatus.FAILED


def test_line_numbers_that_are_not_integers_are_unverified():
    result = verify_invoice(edit(TABLES, 1, 2, 0, "3a"), LABELS)
    assert checks_of(result, "line_numbers")[0].status is CheckStatus.UNVERIFIED
    assert result.status == "unverified"


@pytest.mark.parametrize("table,row,column,text", [
    (0, 2, 6, "18O.00"),  # an item
    (1, 4, 6, "77O.00"),  # a subtotal
    (3, 1, 2, "3OO.00"),  # the tax summary
    (3, 2, 3, "6.O%"),
    (4, 7, 1, "1,235.O2"),  # the totals
])
def test_an_unreadable_figure_is_low_confidence(table, row, column, text):
    result = verify_invoice(edit(TABLES, table, row, column, text), LABELS)
    assert result.status == "low_confidence"
    [check] = checks_of(result, "unreadable")
    assert check.status is CheckStatus.FAILED
    assert (check.table, check.row, check.column) == (table, row, column)
    assert cells(check) == {(table, row, column)}
    assert outcome(result, (table, row, column)) == "failed"
    assert (table, row, column) in unconfirmed_cells(result)


def test_a_blank_totals_row_is_unverified():
    result = verify_invoice(edit(TABLES, 4, 6, 1, ""), LABELS)
    assert result.status != "verified"
    [check] = checks_of(result, "blank_total")
    assert (check.table, check.row, check.column) == (4, 6, 1)


def test_a_heading_row_in_the_totals_table_is_not_a_blank_total():
    table = Table([["Description", "Amount"], *TABLES[4].rows])
    result = verify_invoice([*TABLES[:4], table], LABELS)
    assert result.status == "verified"


def test_a_line_with_only_a_quantity_is_unverified():
    result = one_table(["1", "Bolt", "2", "", "100.00"], *SIMPLE[1:])
    [check] = checks_of(result, "line_net")
    assert check.status is CheckStatus.UNVERIFIED
    assert result.status == "unverified" and outcome(result, (0, 1, 2)) == "not checked"


def test_a_lump_sum_line_is_confirmed_by_the_totals():
    result = one_table(["1", "Call-out fee", "", "", "100.00"], *SIMPLE[1:])
    assert checks_of(result, "line_net") == [] and result.status == "verified"


def test_a_free_item_does_not_confirm_its_quantity():
    result = one_table(SIMPLE[0], ["2", "Sample", "5", "0.00", "0.00"], *SIMPLE[1:],
                       kinds=["item", "item", "other", "other", "other"])
    assert unconfirmed_cells(result) == {(0, 2, 2)}
    assert result.status == "unverified"


def test_a_figure_in_a_column_no_check_reads_is_unconfirmed():
    header = [*HEADER, "With tax"]
    rows = [[*SIMPLE[0], "108.00"], *[[*row, ""] for row in SIMPLE[1:]]]
    result = one_table(*rows, header=header, meanings=[*MEANINGS, "empty"])
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(0, 1, 5)}


def test_a_second_figure_in_a_subtotal_row_is_unconfirmed():
    tables = edit(TABLES, 1, 4, 8, "45.60")
    result = verify_invoice(tables, LABELS)
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(1, 4, 8)}


def test_a_rate_column_in_the_totals_is_unconfirmed():
    rows = [[label, "", value] for label, value in TABLES[4].rows]
    rows[5][1] = "8%"
    result = verify_invoice(with_rows(TABLES, 4, rows), LABELS)
    assert unconfirmed_cells(result) == {(4, 5, 1)} and result.status == "unverified"


def test_totals_under_the_items_beside_a_totals_table_are_unconfirmed():
    rows = [*TABLES[1].rows, ["Carried forward 1,100.00"] * 9]
    labels = [LABELS[0], replace(LABELS[1], rows=[*LABELS[1].rows, "other"]), *LABELS[2:]]
    result = verify_invoice(with_rows(TABLES, 1, rows), labels)
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(1, 5, 0)}


def test_a_total_row_in_the_tax_summary_is_not_passed_over():
    rows = [*TABLES[3].rows, ["", "Total", "1,150.00", "", "75.00"]]
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(3, 3, 2), (3, 3, 4)}


def test_a_spanning_row_in_the_tax_summary_is_not_passed_over():
    rows = [*TABLES[3].rows, ["Total tax 75.00"] * 5]
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(3, 3, 0)}


def test_tax_summary_columns_are_found_in_any_order():
    rows = [[code, rate, tax, taxable] for code, _, taxable, rate, tax in TABLES[3].rows]
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status == "verified"
    assert result.tax_summary[0].taxable == D("300.00")


def test_a_tax_summary_without_percentages_confirms_nothing():
    rows = [[*row[:3], row[3].rstrip("%"), row[4]] for row in TABLES[3].rows]
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status == "unverified"
    assert {(3, 1, 2), (3, 2, 4)} <= unconfirmed_cells(result)


def test_items_without_tax_codes_leave_the_taxable_amounts_unverified():
    labels = [replace(l, columns={**l.columns, 7: "empty"}) if l.role == "line_items" else l
              for l in LABELS]
    result = verify_invoice(TABLES, labels)
    assert result.status == "unverified"
    assert {c.status for c in checks_of(result, "tax_taxable")} == {CheckStatus.UNVERIFIED}
    assert {c.status for c in checks_of(result, "line_tax")} == {CheckStatus.UNVERIFIED}


def test_taxable_amounts_may_include_any_of_the_charges():
    # both charges taxed at the service rate: 800 + 50 + 10
    tables = edit(edit(TABLES, 3, 2, 2, "860.00"), 3, 2, 4, "51.60")
    tables = edit(edit(edit(tables, 4, 5, 1, "75.60"), 4, 7, 1, "1,235.62"), 4, 9, 1, "1,035.62")
    result = verify_invoice(tables, LABELS)
    assert result.status == "verified"
    assert {(4, 3, 1), (4, 4, 1)} <= cells(checks_of(result, "tax_taxable")[1])


@pytest.mark.slow
def test_real_model_labels_verify_without_a_failure():
    from ingest.invoice.labels import label_tables

    with LocalModel() as model:
        labels = label_tables(TABLES, model.ask)
    result = verify_invoice(TABLES, labels)
    assert [c for c in result.checks if c.status is CheckStatus.FAILED] == []
    assert parse_number("1,035.02") == result.totals.balance_due


def test_an_unlabelled_unreadable_figure_in_the_first_totals_row_is_reported():
    table = Table([["", "1,12O.00"], *TABLES[4].rows[2:]])
    result = verify_invoice([*TABLES[:4], table], LABELS)
    assert result.status == "low_confidence"
    assert cells(checks_of(result, "unreadable")[0]) == {(4, 0, 1)}


def test_tax_codes_that_match_no_item_are_unverified_not_failed():
    tables = edit(edit(TABLES, 3, 1, 0, "A"), 3, 2, 0, "B")
    result = verify_invoice(tables, LABELS)
    assert result.status == "unverified"
    assert {c.status for c in checks_of(result, "tax_taxable")} == {CheckStatus.UNVERIFIED}


def test_an_extra_tax_summary_figure_equal_to_a_read_one_is_unconfirmed():
    # a zero-rated row whose total including tax repeats the taxable amount
    rows = [[*row, ""] for row in TABLES[3].rows]
    rows.append(["ZR", "Zero rated", "0.00", "0%", "0.00", "0.00"])
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status != "verified"
    assert (3, 3, 5) in unconfirmed_cells(result)


def test_an_amount_added_after_the_invoice_total_leaves_its_rows_unconfirmed():
    # a late fee of 5.00 is not a deposit, so the balance rows prove nothing
    tables = edit(edit(TABLES, 4, 8, 1, "5.00"), 4, 9, 1, "1,240.02")
    result = verify_invoice(tables, LABELS)
    assert result.status == "unverified"
    [check] = checks_of(result, "balance_due")
    assert check.status is CheckStatus.UNVERIFIED
    assert cells(check) == {(4, 7, 1), (4, 8, 1), (4, 9, 1)}
    assert unconfirmed_cells(result) == {(4, 8, 1), (4, 9, 1)}
    assert outcome(result, (4, 7, 1)) == "passed"  # the invoice total has its own check
    assert outcome(result, (4, 9, 1)) == "not checked"


@pytest.mark.parametrize("text,status", [("999.00", "low_confidence"),
                                         ("77O.00", "low_confidence"),
                                         ("770.00", "verified")])
def test_a_subtotal_labelled_as_the_heading_is_still_checked(text, status):
    labels = [LABELS[0], replace(LABELS[1], rows=[*LABELS[1].rows[:4], "column_header"]),
              *LABELS[2:]]
    result = verify_invoice(edit(TABLES, 1, 4, 6, text), labels)
    assert result.status == status
    assert any((1, 4, 6) in cells(check) for check in result.checks)


def test_a_badly_read_figure_in_a_column_no_check_reads_is_unconfirmed():
    header = [*HEADER, "With tax"]
    rows = [[*SIMPLE[0], "1O8.00"], *[[*row, ""] for row in SIMPLE[1:]]]
    result = one_table(*rows, header=header, meanings=[*MEANINGS, "empty"])
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(0, 1, 5)}


def test_a_badly_read_figure_in_the_first_tax_summary_row_is_not_passed_over():
    # no heading row, and the first row's rate was read badly
    rows = [["ZR", "Zero rated", "O.00", "0.O%", "0.00"], *TABLES[3].rows[1:]]
    result = verify_invoice(with_rows(TABLES, 3, rows), LABELS)
    assert result.status != "verified"
    assert {(3, 0, 3), (3, 0, 4)} <= unconfirmed_cells(result)


@pytest.mark.parametrize("text", ["Section subtotal 999.00 MYR", "Section subtotal 99O.00 MYR",
                                  "Carried 999.00 forward 330.00"])
def test_a_figure_inside_a_spanning_item_row_is_not_passed_over(text):
    rows = [*TABLES[0].rows[:4], [text] * 9]
    result = verify_invoice(with_rows(TABLES, 0, rows), LABELS)
    assert result.status != "verified"
    assert (0, 4, 0) in unconfirmed_cells(result)


def test_a_figure_inside_a_spanning_totals_row_is_not_passed_over():
    table = Table([*TABLES[4].rows, ["Late fee 25.00 applies"] * 2])
    result = verify_invoice([*TABLES[:4], table], LABELS)
    assert result.status == "unverified"
    assert unconfirmed_cells(result) == {(4, 10, 0)}


def test_a_date_in_a_section_title_is_not_a_figure():
    rows = [list(row) for row in TABLES[0].rows]
    rows[1] = ["GOODS 01.01.2030 to 31.01.2030"] * 9
    assert verify_invoice(with_rows(TABLES, 0, rows), LABELS).status == "verified"


@pytest.mark.parametrize("negative_amount", ["-$85.00", "$-85.00", "($85.00)", "$(85.00)"])
def test_invoice_with_currency_prefixes_and_negative_forms_is_verified(negative_amount):
    result = one_table(
        ["1", "Service A", "1", "$380.00", "$380.00"],
        ["2", "Service B", "2", "$85.50", "$171.00"],
        ["3", "Service C", "1", "$118.50", "$118.50"],
        ["4", "Credit", "(1)", "$85.00", negative_amount],
        ["", "Subtotal", "", "", "$584.50"],
        ["", "Total", "", "", "$584.50"],
        ["", "Deposit", "", "", negative_amount],
        ["", "Balance Due", "", "", "$499.50"],
        kinds=["item", "item", "item", "item", "other", "other", "other", "other"],
    )
    assert result.status == "verified"
    assert result.unconfirmed == []
    assert result.items.items[3].net_amount == D("-85.00")
    assert result.totals.net_total == D("584.50")
    assert result.totals.invoice_total == D("584.50")
    assert result.totals.deposit == D("-85.00")
    assert result.totals.balance_due == D("499.50")


@pytest.mark.parametrize("prefix", ["$", "USD ", "US$", "S$", "A$", "EUR ", "€", "GBP ", "£", "¥"])
def test_multi_table_invoice_with_currency_prefixes_is_verified(prefix):
    tables = [
        Table([
            HEADER,
            ["GOODS"] * 5,
            ["1", "Widget", "2", f"{prefix}190.00", f"{prefix}380.00"],
            ["2", "Bracket", "3", f"{prefix}85.00", f"{prefix}255.00"],
            ["3", "Return", "(1)", f"{prefix}50.50", f"({prefix}50.50)"],
            [f"Section subtotal {prefix}584.50"] * 5,
        ]),
        Table([
            ["Subtotal", f"{prefix}584.50"],
            ["Shipping", f"{prefix}15.50"],
            ["Total", f"{prefix}600.00"],
            ["Deposit", f"-{prefix}100.00"],
            ["Balance Due", f"{prefix}500.00"],
        ]),
    ]
    labels = [
        TableLabel(
            "line_items",
            dict(enumerate(MEANINGS)),
            ["column_header", "section_title", "item", "item", "item", "section_subtotal"],
            {},
        ),
        TableLabel("totals", {}, [], {}),
    ]
    result = verify_invoice(tables, labels)
    assert result.status == "verified"
    assert result.unconfirmed == []
    assert result.totals.net_total == D("584.50")
    assert result.totals.invoice_total == D("600.00")
    assert result.totals.balance_due == D("500.00")


def test_unreadable_currency_figure_fails_and_unread_spanning_currency_figure_is_unconfirmed():
    bad = one_table(["1", "Bolt", "2", "$50.00", "$1OO.00"], *SIMPLE[1:])
    assert bad.status == "low_confidence"
    assert checks_of(bad, "unreadable")[0].status is CheckStatus.FAILED

    rows = [*TABLES[0].rows[:4], ["Carried $999.00 forward $330.00"] * 9]
    result = verify_invoice(with_rows(TABLES, 0, rows), LABELS)
    assert result.status != "verified"
    assert (0, 4, 0) in unconfirmed_cells(result)
