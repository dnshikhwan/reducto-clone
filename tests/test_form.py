import json
from dataclasses import replace

import pytest
from invoice_fixture import LABELS, NAMES, TABLES, fixture_doc, scripted

from ingest.invoice.form import process_invoice
from ingest.invoice.labels import TableLabel
from ingest.llm import LocalModel, ModelError
from ingest.models import Box, ParsedDocument, Table

DOCUMENT_FIELDS = ("invoice_number", "invoice_date", "due_date", "currency", "po_number",
                   "vendor", "customer")
LINE_FIELDS = ("line", "sku", "description", "section", "qty", "uom", "unit_price",
               "discount_pct", "net_amount", "tax_code", "tax_amount")
TOTAL_FIELDS = ("gross", "discounts", "net_total", "total_tax", "rounding", "invoice_total",
                "deposit", "balance_due")


def form_of(tables=TABLES, labels=LABELS, markdown=None, names=NAMES):
    doc = fixture_doc() if markdown is None else fixture_doc(markdown)
    return process_invoice(replace(doc, tables=tables), scripted(labels, names))


def details(*rows, fields):
    """The form's document part, with `rows` as the table of document details."""
    tables = [*TABLES[:2], Table(list(rows), page=2), *TABLES[3:]]
    labels = [*LABELS[:2], TableLabel("document_details", {}, [], fields), *LABELS[3:]]
    return form_of(tables, labels)["document"]


def test_standard_form_holds_only_printed_values():
    form = process_invoice(fixture_doc(), scripted(LABELS))
    assert form["status"] == "verified"
    assert form["document"] == {
        "invoice_number": "EX-001", "invoice_date": "1 Jan 2030", "due_date": None,
        "currency": "MYR", "po_number": None, "vendor": "Kedai Contoh Sdn Bhd",
        "customer": "Example Buyer Bhd"}
    assert form["line_items"][0] == {
        "line": "1", "sku": "A-1", "description": "Widget", "section": "GOODS", "qty": "2",
        "uom": "unit", "unit_price": "100.00", "discount_pct": "10", "net_amount": "180.00",
        "tax_code": "SR", "tax_amount": "14.40"}
    assert len(form["line_items"]) == 4
    assert form["line_items"][3]["net_amount"] == "-30.00"
    assert form["totals"] == {
        "gross": "1120.00", "discounts": "-20.00", "net_total": "1100.00",
        "total_tax": "75.00", "rounding": "0.02", "invoice_total": "1235.02",
        "deposit": "-200.00", "balance_due": "1035.02"}
    assert form["charges"] == [{"label": "Freight", "amount": "50.00"},
                               {"label": "Insurance", "amount": "10.00"}]
    assert form["tax_summary"] == [
        {"code": "SR", "taxable": "300.00", "rate": "8", "tax": "24.00"},
        {"code": "SV", "taxable": "850.00", "rate": "6", "tax": "51.00"}]
    assert form["unconfirmed"] == []


def test_form_is_plain_json():
    form = form_of()
    assert json.loads(json.dumps(form)) == form


def test_a_document_with_nothing_on_it_gives_empty_fields():
    form = process_invoice(ParsedDocument("x.pdf", "", [], 1, {}, 0.0), scripted([]))
    assert form["status"] == "unverified"
    assert form["document"] == dict.fromkeys(DOCUMENT_FIELDS)
    assert form["totals"] == dict.fromkeys(TOTAL_FIELDS)
    assert (form["line_items"], form["charges"], form["tax_summary"]) == ([], [], [])


def test_a_missing_item_value_is_empty():
    labour = form_of()["line_items"][2]
    assert labour["discount_pct"] == "0"  # a printed dash is nil
    form = form_of([_without_column(TABLES[0], 1), *TABLES[1:]])
    assert form["line_items"][0]["sku"] is None
    assert set(form["line_items"][0]) == set(LINE_FIELDS)


def _without_column(table, column):
    return replace(table, rows=[
        row if len(set(row)) == 1 else [*row[:column], "", *row[column + 1:]]
        for row in table.rows])


@pytest.mark.parametrize("names", [
    {"vendor": "Kedai Contoh Berhad", "customer": "Example Buyer Bhd"},  # not in the text
    {"vendor": "Kedai Con", "customer": "Example Buyer Bhd"},  # part of a word
    {"vendor": "kedai contoh sdn bhd", "customer": "Example Buyer Bhd"},  # not as written
    {"vendor": "", "customer": "Example Buyer Bhd"},
])
def test_vendor_not_in_the_text_is_dropped(names):
    document = form_of(names=names)["document"]
    assert document["vendor"] is None
    assert document["customer"] == "Example Buyer Bhd"


def test_a_name_beyond_the_start_of_the_text_is_dropped():
    markdown = "Example Buyer Bhd\n" + "x " * 800 + "Kedai Contoh Sdn Bhd"
    document = form_of(markdown=markdown)["document"]
    assert (document["vendor"], document["customer"]) == (None, "Example Buyer Bhd")


def test_only_the_start_of_the_text_is_asked_about():
    prompts = []
    answers = scripted(LABELS)

    def ask(prompt, schema):
        if "vendor" in schema["properties"]:
            prompts.append(prompt)
        return answers(prompt, schema)

    process_invoice(fixture_doc("a" * 1500 + "UNSEEN"), ask)
    assert len(prompts) == 1 and "a" * 1500 in prompts[0] and "UNSEEN" not in prompts[0]


def test_names_are_matched_against_the_text_without_markdown_escapes():
    names = {"vendor": "Ali & Sons_MY", "customer": "Example Buyer Bhd"}
    markdown = "## Ali &amp; Sons\\_MY\n\nExample Buyer Bhd"
    assert form_of(markdown=markdown, names=names)["document"]["vendor"] == "Ali & Sons_MY"


def test_missing_detail_fields_are_extracted_verbatim_from_free_text():
    markdown = (
        "## Apex Inc.\n"
        "Bill To: Meridian Bhd\n"
        "Invoice No: APX-2026-100\n"
        "Invoice Date: 15 Mar 2026\n"
        "Due Date: 14 Apr 2026\n"
        "PO Number: PO-884\n"
        "Currency: USD\n"
    )
    answers = {
        "vendor": "Apex Inc.",
        "customer": "Meridian Bhd",
        "invoice_number": "APX-2026-100",
        "invoice_date": "15 Mar 2026",
        "due_date": "14 Apr 2026",
        "po_number": "PO-884",
        "currency": "USD",
    }
    # Drop the document_details table (index 2) so all detail fields come from free text
    tables = [*TABLES[:2], *TABLES[3:]]
    labels = [*LABELS[:2], *LABELS[3:]]
    form = form_of(tables=tables, labels=labels, markdown=markdown, names=answers)
    assert form["document"] == answers
    assert "document.invoice_number" not in form["sources"]


def test_free_text_detail_fields_not_printed_verbatim_are_dropped():
    markdown = "## Apex Inc.\nInvoice No: APX-2026-100\nInvoice Date: 15 Mar 2026\n"
    answers = {
        "vendor": "Apex Inc.",
        "customer": "",
        "invoice_number": "APX-2026-10",  # partial token
        "invoice_date": "2026-03-15",     # reformatted, not verbatim
        "due_date": "14 Apr 2026",        # invented
        "po_number": "PO-999",            # invented
        "currency": "USD",                # invented
    }
    tables = [*TABLES[:2], *TABLES[3:]]
    labels = [*LABELS[:2], *LABELS[3:]]
    doc = form_of(tables=tables, labels=labels, markdown=markdown, names=answers)["document"]
    assert doc["vendor"] == "Apex Inc."
    assert doc["invoice_number"] is None
    assert doc["invoice_date"] is None
    assert doc["due_date"] is None
    assert doc["po_number"] is None
    assert doc["currency"] is None


def test_table_details_take_precedence_and_are_not_reasked_in_free_text():
    asked_props = []
    base = scripted(LABELS)

    def ask(prompt, schema):
        if "vendor" in schema["properties"]:
            asked_props.append(set(schema["properties"]))
            return {"vendor": "Kedai Contoh Sdn Bhd", "customer": "Example Buyer Bhd",
                    "due_date": "31 Jan 2030", "po_number": "PO-FREE-1"}
        return base(prompt, schema)

    markdown = (
        "## Kedai Contoh Sdn Bhd\nBill to: Example Buyer Bhd\n"
        "Due Date: 31 Jan 2030\nPO Number: PO-FREE-1\n"
    )
    form = process_invoice(fixture_doc(markdown), ask)
    # Table 2 already provided invoice_number, invoice_date, currency
    assert asked_props == [{"vendor", "customer", "due_date", "po_number"}]
    assert form["document"]["invoice_number"] == "EX-001"
    assert form["document"]["due_date"] == "31 Jan 2030"
    assert form["document"]["po_number"] == "PO-FREE-1"
    assert "document.invoice_number" in form["sources"]
    assert "document.po_number" not in form["sources"]


@pytest.mark.parametrize("row,expected", [
    (["Invoice No.", ":", "EX-002"], "EX-002"),
    (["Invoice No.", ": EX-002"], "EX-002"),
    (["Invoice No.", "EX-002", "EX-002"], "EX-002"),  # a cell spanning two columns
    (["", "Invoice No.", "EX-002"], "EX-002"),
    (["Invoice No.", ""], None),
    (["Invoice No.", "Invoice No."], None),
    (["Invoice No.", "EX-002", "Date", "1 Jan 2030"], None),  # which is it? do not guess
])
def test_a_detail_value_is_the_one_cell_beside_its_label(row, expected):
    assert details(row, fields={0: "invoice_number"})["invoice_number"] == expected


def test_the_first_row_giving_a_field_a_value_wins():
    rows = (["Your ref", ""], ["PO No.", "PO-1"], ["PO Date", "2 Jan 2030"])
    fields = {0: "po_number", 1: "po_number", 2: "po_number"}
    assert details(*rows, fields=fields)["po_number"] == "PO-1"


def test_every_value_names_the_cell_it_was_copied_from():
    box = Box(1, 2, 3, 4, "TOPLEFT")
    boxes = [[box] * len(row) for row in TABLES[4].rows]
    sources = form_of([*TABLES[:4], replace(TABLES[4], cell_boxes=boxes)])["sources"]

    def cell(key):
        source = sources[key]
        return source["table"], source["row"], source["column"]

    assert cell("document.invoice_number") == (2, 0, 1)
    assert cell("line_items.0.net_amount") == (0, 2, 6)
    assert cell("line_items.0.section") == (0, 1, 0)
    assert cell("totals.invoice_total") == (4, 7, 1)
    assert cell("charges.1.amount") == (4, 4, 1)
    assert cell("tax_summary.1.tax") == (3, 2, 4)
    assert cell("section_subtotals.0.stated") == (0, 4, 0)
    assert sources["totals.invoice_total"]["page"] == 2
    assert sources["totals.invoice_total"]["bbox"] == {
        "left": 1, "top": 2, "right": 3, "bottom": 4, "origin": "TOPLEFT"}
    assert "document.vendor" not in sources  # page text has no cell
    assert "document.due_date" not in sources


def test_section_subtotals_are_kept():
    assert form_of()["section_subtotals"] == [
        {"stated": "330.00", "items": [0, 1]}, {"stated": "770.00", "items": [2, 3]}]


def test_label_disagreements_are_recorded():
    swapped = dict(LABELS[0].columns) | {4: "net_amount", 6: "unit_price"}
    form = form_of(labels=[replace(LABELS[0], columns=swapped), *LABELS[1:]])
    assert any("net_amount read from column 6" in note for note in form["notes"])


def test_checks_keep_their_table_and_figures():
    form = form_of()
    line = next(check for check in form["checks"] if check["rule"] == "line_net")
    assert set(line) == {"rule", "status", "column", "row", "detail", "table", "figures"}
    assert (line["status"], line["table"], line["row"], line["column"]) == ("passed", 0, 2, 6)
    assert [(f["page"], f["table"], f["row"], f["column"]) for f in line["figures"]] == [
        (1, 0, 2, 3), (1, 0, 2, 4), (1, 0, 2, 5), (1, 0, 2, 6)]


def test_unconfirmed_figures_are_listed_with_their_cells():
    tables = [*TABLES[:4], replace(TABLES[4], rows=TABLES[4].rows[:5])]  # no invoice total
    form = form_of(tables)
    assert form["status"] == "unverified"
    assert form["unconfirmed"]
    assert len(form["unconfirmed_sources"]) == len(form["unconfirmed"])
    assert set(form["unconfirmed_sources"][0]) == {"page", "table", "row", "column", "bbox"}


def test_a_deposit_added_up_from_two_rows_is_not_stored():
    rows = [*TABLES[4].rows[:8], ["Deposit received", "(150.00)"], ["Voucher", "(50.00)"],
            ["AMOUNT DUE", "1,035.02"]]
    form = form_of([*TABLES[:4], replace(TABLES[4], rows=rows)])
    assert form["totals"]["balance_due"] == "1035.02"
    assert form["totals"]["deposit"] is None  # -200.00 is printed nowhere
    assert "totals.deposit" not in form["sources"]


def test_a_failing_model_reaches_the_caller():
    def ask(prompt, schema):
        raise ModelError("the server stopped")

    with pytest.raises(ModelError, match="the server stopped"):
        process_invoice(fixture_doc(), ask)


def test_a_model_failing_on_the_names_reaches_the_caller():
    answers = scripted(LABELS)

    def ask(prompt, schema):
        if "vendor" in schema["properties"]:
            raise ModelError("unreadable answer")
        return answers(prompt, schema)

    with pytest.raises(ModelError):
        process_invoice(fixture_doc(), ask)


@pytest.mark.slow
def test_real_model_fills_the_standard_form():
    with LocalModel() as model:
        form = process_invoice(fixture_doc(), model.ask)
    assert form["status"] != "low_confidence"
    assert form["document"]["invoice_number"] == "EX-001"
    assert form["document"]["vendor"] == "Kedai Contoh Sdn Bhd"
    assert form["document"]["customer"] == "Example Buyer Bhd"
    assert form["totals"]["balance_due"] == "1035.02"
