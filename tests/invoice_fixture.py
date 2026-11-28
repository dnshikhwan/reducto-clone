"""An invented two-page invoice, shaped the way Docling reads one, with its correct labels."""
import re

from ingest.invoice.labels import TableLabel
from ingest.models import ParsedDocument, Table

_HEADER = ["#", "SKU", "Description", "Qty UoM", "Unit Price", "Disc %", "Net Amt", "Tax", "Tax Amt"]


def _collapsed(text: str) -> list[str]:
    """Docling repeats a cell that spans the whole row in every column."""
    return [text] * len(_HEADER)


TABLES = [
    Table([
        _HEADER,
        _collapsed("GOODS"),
        ["1", "A-1", "Widget", "2 unit", "100.00", "10%", "180.00", "SR", "14.40"],
        ["2", "A-2", "Bracket", "3 pcs", "50.00", "-", "150.00", "SR", "12.00"],
        _collapsed("Section subtotal - Goods 330.00"),
    ], page=1),
    Table([
        _HEADER,
        _collapsed("LABOUR"),
        ["3", "S-1", "Installation", "4 day", "200.00", "-", "800.00", "SV", "48.00"],
        ["4", "C-1", "Credit for return", "(1) pcs", "30.00", "-", "(30.00)", "SR", "(2.40)"],
        ["", "", *["Section subtotal - Labour"] * 4, "770.00", "", ""],
    ], page=2),
    Table([
        ["Invoice No.", "EX-001"],
        ["Invoice Date", "1 Jan 2030"],
        ["Currency", "MYR"],
    ], page=2),
    Table([
        ["Code", "Description", "Taxable", "Rate", "Tax"],
        ["SR", "Sales tax", "300.00", "8%", "24.00"],
        ["SV", "Service tax", "850.00", "6%", "51.00"],
    ], page=2),
    Table([
        ["Gross before discounts", "1,120.00"],
        ["Less discounts", "(20.00)"],
        ["Net", "1,100.00"],
        ["Freight", "50.00"],
        ["Insurance", "10.00"],
        ["Total tax", "75.00"],
        ["Rounding", "0.02"],
        ["TOTAL PAYABLE (MYR)", "1,235.02"],
        ["Deposit received", "(200.00)"],
        ["AMOUNT DUE", "1,035.02"],
    ], page=2),
]

_COLUMNS = dict(enumerate([
    "line_number", "product_code", "description", "quantity", "unit_price",
    "discount_percent", "net_amount", "tax_code", "tax_amount"]))
_ROWS = ["column_header", "section_title", "item", "item", "section_subtotal"]

LABELS = [
    TableLabel("line_items", _COLUMNS, _ROWS, {}),
    TableLabel("line_items", _COLUMNS, _ROWS, {}),
    TableLabel("document_details", {}, [], {0: "invoice_number", 1: "invoice_date", 2: "currency"}),
    TableLabel("tax_summary", {}, [], {}),
    TableLabel("totals", {}, [], {}),
]


MARKDOWN = """## Kedai Contoh Sdn Bhd

Tax invoice

Bill to: Example Buyer Bhd
"""
NAMES = {"vendor": "Kedai Contoh Sdn Bhd", "customer": "Example Buyer Bhd"}


def fixture_doc(markdown: str = MARKDOWN) -> ParsedDocument:
    return ParsedDocument("invoice.pdf", markdown, TABLES, 2, {}, 0.0)


def asked_rows(prompt: str) -> list[int]:
    return [int(n) for n in re.findall(r"^row (\d+):", prompt, re.MULTILINE)]


def scripted(labels: list[TableLabel], names: dict[str, str] = NAMES):
    """An `ask` that gives the answers in `labels`, which tables must be asked about in order,
    and `names` when asked who the vendor and customer are."""
    remaining = iter(labels)
    current = None

    def ask(prompt: str, schema: dict) -> dict:
        nonlocal current
        properties = schema["properties"]
        if "vendor" in properties:
            return dict(names)
        if "role" in properties:
            current = next(remaining)
            return {"description": "some rows", "role": current.role}
        if "column_0" in properties:
            return {f"column_{c}": meaning for c, meaning in current.columns.items()}
        if "kind" in properties["rows"]["items"]["properties"]:
            named = {"section_title": "section_heading"}
            return {"rows": [
                {"row": i, "starts_with": "x", "kind": named.get(current.rows[i], current.rows[i])}
                for i in asked_rows(prompt)]}
        return {"rows": [{"row": i, "label": "x", "field": current.fields[i]}
                         for i in asked_rows(prompt)]}

    return ask
