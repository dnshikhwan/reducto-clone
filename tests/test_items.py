from dataclasses import replace
from decimal import Decimal as D

import pytest

from invoice_fixture import LABELS, TABLES

from ingest.invoice.items import _is_figure, read_items
from ingest.invoice.labels import TableLabel
from ingest.models import Box, Source, Table

HEADER = ["No", "Description", "Qty", "Unit Price", "Amount"]
MEANINGS = ["line_number", "description", "quantity", "unit_price", "net_amount"]


def relabel(labels, index, changes):
    changed = list(labels)
    changed[index] = replace(changed[index], columns={**changed[index].columns, **changes})
    return changed


def edit(tables, table, row, column, text):
    rows = [list(cells) for cells in tables[table].rows]
    rows[row][column] = text
    return [replace(t, rows=rows) if i == table else t for i, t in enumerate(tables)]


def item_label(kinds, meanings=MEANINGS):
    return TableLabel("line_items", dict(enumerate(meanings)), kinds, {})


def simple(*rows, kinds=None):
    """One item table under HEADER; `kinds` defaults to every row being an item."""
    table = Table([HEADER, *rows])
    return read_items([table], [item_label(["column_header", *(kinds or ["item"] * len(rows))])])


def test_reads_items_across_both_pages():
    got = read_items(TABLES, LABELS)
    assert [i.line for i in got.items] == ["1", "2", "3", "4"]
    assert [i.section for i in got.items] == ["GOODS", "GOODS", "LABOUR", "LABOUR"]
    assert (got.items[3].qty, got.items[3].net_amount, got.items[3].uom) == (
        D("-1"), D("-30.00"), "pcs")
    assert [(s.stated, s.items) for s in got.subtotals] == [
        (D("330.00"), [0, 1]), (D("770.00"), [2, 3])]
    assert [s.source for s in got.subtotals] == [(0, 4), (1, 4)]
    assert (got.trailing, got.unreadable, got.notes) == ([], [], [])


def test_copies_every_field_of_an_item():
    first = read_items(TABLES, LABELS).items[0]
    assert (first.line, first.sku, first.description, first.section, first.uom, first.tax_code) == (
        "1", "A-1", "Widget", "GOODS", "unit", "SR")
    assert (first.qty, first.unit_price, first.discount_pct, first.net_amount, first.tax_amount) == (
        D("2"), D("100.00"), D("10"), D("180.00"), D("14.40"))
    assert first.source == (0, 2)
    assert read_items(TABLES, LABELS).items[1].discount_pct == D("0")


def test_tables_that_are_not_item_tables_are_ignored():
    got = read_items(TABLES[2:], LABELS[2:])
    assert (got.items, got.subtotals, got.trailing) == ([], [], [])


def test_wrong_column_labels_are_corrected_by_arithmetic():
    wrong = relabel(LABELS, 0, {4: "net_amount", 6: "unit_price"})
    got = read_items(TABLES, wrong)
    assert got.items[0].net_amount == D("180.00") and got.notes
    assert [i.unit_price for i in got.items] == [D("100.00"), D("50.00"), D("200.00"), D("30.00")]


def test_a_missing_figure_column_label_is_found_by_arithmetic():
    wrong = relabel(relabel(LABELS, 0, {3: "empty"}), 1, {3: "empty"})
    got = read_items(TABLES, wrong)
    assert [i.qty for i in got.items] == [D("2"), D("3"), D("4"), D("-1")]
    assert len(got.notes) == 2


def test_net_swapped_with_tax_keeps_the_tax_column():
    swapped = {6: "tax_amount", 8: "net_amount"}
    got = read_items(TABLES, relabel(relabel(LABELS, 0, swapped), 1, swapped))
    assert (got.items[0].net_amount, got.items[0].tax_amount) == (D("180.00"), D("14.40"))


def test_the_models_choice_is_kept_when_no_columns_add_up():
    got = simple(["1", "Bolt", "2", "5.00", "99.00"], ["2", "Nut", "3", "4.00", "77.00"])
    assert [(i.qty, i.unit_price, i.net_amount) for i in got.items] == [
        (D("2"), D("5.00"), D("99.00")), (D("3"), D("4.00"), D("77.00"))]
    assert got.notes == []


def test_description_labelled_product_code_beside_the_real_sku_column():
    # The real model does this on the fixture: two columns are then product_code.
    wrong = relabel(relabel(LABELS, 0, {2: "product_code"}), 1, {2: "product_code"})
    got = read_items(TABLES, wrong)
    assert [i.description for i in got.items] == [
        "Widget", "Bracket", "Installation", "Credit for return"]
    assert [i.sku for i in got.items] == ["A-1", "A-2", "S-1", "C-1"]
    assert got.notes


def test_missing_description_label_uses_longest_text_column():
    meanings = ["line_number", "empty", "quantity", "unit_price", "net_amount"]
    table = Table([HEADER, ["1", "Hex bolt, zinc plated", "2", "5.00", "10.00"]])
    got = read_items([table], [item_label(["column_header", "item"], meanings)])
    assert got.items[0].description == "Hex bolt, zinc plated"
    assert got.items[0].sku is None


def test_item_labelled_as_something_else_is_still_an_item():
    kinds = ["column_header", "section_title", "section_subtotal", "other", "section_subtotal"]
    got = read_items(TABLES, [replace(LABELS[0], rows=kinds), *LABELS[1:]])
    assert [i.line for i in got.items] == ["1", "2", "3", "4"]
    assert [s.stated for s in got.subtotals] == [D("330.00"), D("770.00")]


def test_a_subtotal_labelled_item_is_not_an_item():
    kinds = ["column_header", "section_title", "item", "item", "item"]
    got = read_items(TABLES, [LABELS[0], replace(LABELS[1], rows=kinds), *LABELS[2:]])
    assert len(got.items) == 4 and got.subtotals[1].stated == D("770.00")


def test_a_numbered_line_with_only_an_amount_is_an_item():
    got = simple(["1", "Bolt", "2", "5.00", "10.00"], ["2", "Call-out fee", "", "", "80.00"])
    assert [(i.description, i.qty, i.net_amount) for i in got.items] == [
        ("Bolt", D("2"), D("10.00")), ("Call-out fee", None, D("80.00"))]


def test_unreadable_figure_is_reported():
    got = read_items(edit(TABLES, 0, 2, 6, "18O.00"), LABELS)
    assert got.unreadable == [(0, 2, "18O.00")]
    assert len(got.items) == 4 and got.items[0].net_amount is None


def test_unreadable_subtotal_in_a_spanning_row_is_reported():
    rows = [list(row) for row in TABLES[0].rows]
    rows[4] = ["Section subtotal - Goods 33O.00"] * 9
    got = read_items([replace(TABLES[0], rows=rows), *TABLES[1:]], LABELS)
    assert got.unreadable == [(0, 4, "33O.00")]
    assert got.subtotals[0].stated is None and got.items[2].section == "LABOUR"


def test_unreadable_subtotal_in_its_own_column_is_reported():
    got = read_items(edit(TABLES, 1, 4, 6, "77O.00"), LABELS)
    assert got.unreadable == [(1, 4, "77O.00")]
    assert got.subtotals[1].stated is None


def test_totals_under_the_items_become_trailing_rows():
    got = simple(
        ["1", "Bolt", "2", "30.00", "60.00"],
        ["2", "Nut", "4", "10.00", "40.00"],
        ["", "Subtotal", "", "", "100.00"],
        ["", "SST 8%", "", "", "8.00"],
        ["", "Grand Total", "", "", "108.00"],
        kinds=["item", "item", "section_subtotal", "other", "other"])
    assert len(got.items) == 2 and got.subtotals == []
    assert got.trailing == [
        ("Subtotal", D("100.00")), ("SST 8%", D("8.00")), ("Grand Total", D("108.00"))]
    assert [(s.row, s.column) for s in got.trailing_sources] == [(3, 4), (4, 4), (5, 4)]


def test_totals_after_the_last_section_subtotal_are_trailing():
    rows = [list(row) for row in TABLES[1].rows] + [["Grand Total 1,100.00"] * 9]
    labels = [LABELS[0], replace(LABELS[1], rows=[*LABELS[1].rows, "other"])]
    got = read_items([TABLES[0], replace(TABLES[1], rows=rows)], labels)
    assert [s.stated for s in got.subtotals] == [D("330.00"), D("770.00")]
    assert got.trailing == [("Grand Total", D("1100.00"))]


def test_totals_under_a_titled_list_without_section_subtotals_are_trailing():
    got = simple(
        ["PARTS"] * 5,
        ["1", "Bolt", "2", "50.00", "100.00"],
        ["", "Subtotal", "", "", "100.00"],
        ["", "Total", "", "", "100.00"],
        kinds=["section_title", "item", "other", "other"])
    assert got.subtotals == []
    assert [value for _, value in got.trailing] == [D("100.00"), D("100.00")]


def test_a_section_continues_onto_the_next_page():
    # Docling may merge two neighbouring heading cells on one of the pages.
    merged = ["No", "Description", "Qty", "", "Unit Price Amount"]
    tables = [Table([merged, ["PARTS"] * 5, ["1", "Bolt", "2", "5.00", "10.00"]], page=1),
              Table([HEADER, ["2", "Nut", "1", "4.00", "4.00"], ["Parts total 14.00"] * 5], page=2)]
    labels = [item_label(["column_header", "section_title", "item"]),
              item_label(["column_header", "item", "section_subtotal"])]
    got = read_items(tables, labels)
    assert [i.section for i in got.items] == ["PARTS", "PARTS"]
    assert [(s.stated, s.items) for s in got.subtotals] == [(D("14.00"), [0, 1])]


def test_a_table_with_other_columns_does_not_inherit_the_section():
    tables = [Table([HEADER, ["PARTS"] * 5, ["1", "Bolt", "2", "5.00", "10.00"]]),
              Table([["Description", "Qty", "Unit Price", "Amount"], ["Fitting", "1", "4.00", "4.00"]])]
    labels = [item_label(["column_header", "section_title", "item"]),
              item_label(["column_header", "item"], MEANINGS[1:])]
    got = read_items(tables, labels)
    assert [(i.description, i.section, i.net_amount) for i in got.items] == [
        ("Bolt", "PARTS", D("10.00")), ("Fitting", None, D("4.00"))]


def test_separate_unit_column_and_blank_discount():
    header = ["Description", "Qty", "UoM", "Price", "Disc", "Amount"]
    meanings = ["description", "quantity", "unit_of_measure", "unit_price", "discount_percent",
                "net_amount"]
    table = Table([header, ["Cable", "3", "m", "RM 2.00", "", "6.00"]])
    got = read_items([table], [item_label(["column_header", "item"], meanings)])
    item = got.items[0]
    assert (item.qty, item.uom, item.unit_price, item.discount_pct, item.line) == (
        D("3"), "m", D("2.00"), None, None)


def test_every_copied_value_keeps_where_it_was_read():
    boxes = [[Box(c, r, c + 1, r + 1, "TOPLEFT") for c in range(9)] for r in range(5)]
    boxes[2][1] = None  # Docling gives no box for some cells
    tables = [TABLES[0], replace(TABLES[1], cell_boxes=boxes)]
    got = read_items(tables, LABELS[:2])
    third = got.items[2]
    assert third.sources["net_amount"] == Source(2, 1, 2, 6, Box(6, 2, 7, 3, "TOPLEFT"))
    assert third.sources["sku"] == Source(2, 1, 2, 1, None)
    assert third.sources["uom"] == third.sources["qty"]
    assert (third.sources["section"].row, third.sources["section"].column) == (1, 0)
    assert set(third.sources) == {
        "line", "sku", "description", "section", "qty", "uom", "unit_price", "discount_pct",
        "net_amount", "tax_code", "tax_amount"}
    assert got.items[0].sources["net_amount"] == Source(1, 0, 2, 6, None)
    assert got.subtotals[1].stated_source == Source(2, 1, 4, 6, Box(6, 4, 7, 5, "TOPLEFT"))


def test_a_short_row_does_not_stop_the_reading():
    got = simple(["1", "Bolt", "2", "5.00", "10.00"], ["3.5x"], kinds=["item", "other"])
    assert len(got.items) == 1 and got.unreadable == [(0, 2, "3.5x")]


def test_a_line_number_is_not_a_money_figure():
    got = simple(["1", "Bolt", "2", "5.00", "10.00"], ["2", "See attached list", "", "", ""],
                 kinds=["item", "other"])
    assert len(got.items) == 1 and got.trailing == []


def test_a_billed_row_labelled_as_the_heading_is_not_lost():
    # a continuation page with no printed heading, its first row mislabelled
    tables = [Table([HEADER, ["PARTS"] * 5, ["1", "Bolt", "2", "5.00", "10.00"]], page=1),
              Table([["2", "Nut", "1", "4.00", "4.00"], ["Parts total 14.00"] * 5], page=2)]
    labels = [item_label(["column_header", "section_title", "item"]),
              item_label(["column_header", "section_subtotal"])]
    got = read_items(tables, labels)
    assert [(i.description, i.section) for i in got.items] == [("Bolt", "PARTS"), ("Nut", "PARTS")]
    assert [(s.stated, s.items) for s in got.subtotals] == [(D("14.00"), [0, 1])]


def test_a_spanning_row_labelled_as_the_heading_is_still_read():
    got = simple(["PARTS"] * 5, ["1", "Bolt", "2", "5.00", "10.00"], ["Parts total 10.00"] * 5,
                 kinds=["column_header", "item", "column_header"])
    assert got.items[0].section == "PARTS"
    assert [s.stated for s in got.subtotals] == [D("10.00")]


@pytest.mark.parametrize("kind", ["section_subtotal", "other"])
def test_a_total_row_with_a_total_quantity_is_not_an_item(kind):
    got = simple(["1", "Bolt", "2", "30.00", "60.00"], ["2", "Nut", "5", "8.00", "40.00"],
                 ["", "Total", "7", "", "100.00"], kinds=["item", "item", kind])
    assert len(got.items) == 2
    assert got.trailing == [("Total", D("100.00"))]


def test_a_total_quantity_under_a_label_spread_over_the_price_is_not_an_item():
    got = simple(["1", "Bolt", "2", "30.00", "60.00"], ["", "Total", "2", "Total", "60.00"],
                 kinds=["item", "other"])
    assert len(got.items) == 1 and [value for _, value in got.trailing] == [D("60.00")]


@pytest.mark.parametrize("text", ["999.00", "77O.00", "RM 77O.00", "$77O.00", "USD 77O.00"])
def test_a_row_with_one_figure_labelled_as_the_heading_is_not_lost(text):
    rows = [list(row) for row in TABLES[1].rows]
    rows[4][6] = text
    labels = replace(LABELS[1], rows=[*LABELS[1].rows[:4], "column_header"])
    got = read_items([TABLES[0], replace(TABLES[1], rows=rows)], [LABELS[0], labels])
    read = [s.stated for s in got.subtotals] + [value for _, value in got.trailing]
    assert len(read) == 2
    assert got.unreadable == [] if text == "999.00" else got.unreadable[0][:2] == (1, 4)


@pytest.mark.parametrize("price,net,subtotal", [
    ("$190.00", "$380.00", "$380.00"),
    ("USD 190.00", "USD 380.00", "USD 380.00"),
    ("S$42.75", "S$85.50", "S$85.50"),
    ("€292.25", "€584.50", "€584.50"),
])
def test_reads_items_and_spanning_subtotals_with_currency_prefixes(price, net, subtotal):
    got = simple(
        ["GOODS"] * 5,
        ["1", "Widget", "2", price, net],
        [f"Section subtotal {subtotal}"] * 5,
        kinds=["section_title", "item", "section_subtotal"],
    )
    assert (got.items[0].unit_price, got.items[0].net_amount) == (
         got.subtotals[0].stated / 2, got.subtotals[0].stated
    )
    assert got.unreadable == []


@pytest.mark.parametrize("text, unit", [
    ("2 man-day", "man-day"), ("2 man-d ay", "man-d ay"),  # the second wrapped in its cell
    ("2 sq. m", "sq. m"), ("2 kg/m", "kg/m")])
def test_a_quantity_with_a_compound_unit_is_read(text, unit):
    got = simple(["1", "Fitting", text, "5.00", "10.00"])
    assert (got.items[0].qty, got.items[0].uom, got.unreadable) == (D("2"), unit, [])


@pytest.mark.parametrize("text", ["2 year on site warranty", "2 x 5", "2O man-day"])
def test_words_after_a_number_are_not_taken_for_a_unit(text):
    got = simple(["1", "Fitting", text, "5.00", "10.00"])
    assert got.items[0].qty is None and got.unreadable == [(0, 1, text)]


def test_a_number_before_two_words_is_not_a_figure_by_itself():
    # only a quantity column may hold a compound unit; elsewhere it is ordinary text
    assert not _is_figure("3 year plan")
