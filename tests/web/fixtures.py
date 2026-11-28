"""Shared invoice fixtures with cell boxes, page sizes, and text blocks for dashboard tests."""
from dataclasses import replace

from invoice_fixture import LABELS, MARKDOWN, NAMES, TABLES, scripted

from ingest.invoice.form import process_invoice
from ingest.models import Box, ParsedDocument, Table, TextBlock


def _with_boxes(table: Table) -> Table:
    boxes = [
        [Box(c * 40 + 10, r * 20 + 10, c * 40 + 35, r * 20 + 25, "TOPLEFT")
         for c in range(len(row))]
        for r, row in enumerate(table.rows)
    ]
    return replace(table, cell_boxes=boxes)


def fixture_doc(markdown: str = MARKDOWN) -> ParsedDocument:
    tables = [_with_boxes(table) for table in TABLES]
    texts = [
        TextBlock("Tax invoice — Kedai Contoh Sdn Bhd", 1, Box(60, 80, 240, 160, "TOPLEFT")),
    ]
    return ParsedDocument(
        source="invoice.pdf",
        markdown=markdown,
        tables=tables,
        page_count=2,
        page_grades={},
        seconds=0.0,
        page_sizes={1: (600.0, 800.0), 2: (600.0, 800.0)},
        texts=texts,
    )


def fixture_form(doc: ParsedDocument | None = None) -> dict:
    return process_invoice(doc or fixture_doc(), scripted(LABELS, NAMES))
