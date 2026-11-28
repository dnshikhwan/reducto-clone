"""Ask the model what each table, column and row is. It picks from fixed lists; no value
it writes is kept."""
from dataclasses import dataclass

from ingest.llm import Ask
from ingest.models import Table

_ROLES = ["line_items", "totals", "tax_summary", "document_details", "other"]
_COLUMNS = ["description", "quantity", "unit_price", "discount_percent", "net_amount",
            "tax_amount", "line_number", "product_code", "unit_of_measure", "tax_code", "empty"]
_KINDS = ["column_header", "item", "section_heading", "section_subtotal", "other"]
_FIELDS = ["invoice_number", "invoice_date", "due_date", "currency", "po_number", "other"]
# More rows than this in one question would not fit the model's context.
_BATCH = 25

# The first three wordings were measured; keep them.
_ROLE_PROMPT = """Here is one table taken from an invoice:

{rows}

First describe in one sentence what its rows contain. Then choose its kind:
- line_items: a list of products or services, each with quantity and price
- totals: summary amounts such as subtotal, freight, tax, total, balance due
- tax_summary: one row per tax code with taxable amount and rate
- document_details: invoice number, dates, payment terms, references (no money)
- other"""

_COLUMN_PROMPT = """These are the columns of an invoice's item table. For each column, say what it holds. A column holding quantity and unit together counts as quantity.

{columns}"""

_ROW_PROMPT = """Rows of an invoice's item table:

{rows}

Classify every row.
column_header = the column titles; item = one billed line, starting with its line number; section_heading = a title for a group, with no amount; section_subtotal = a group's sum."""

_FIELD_PROMPT = """Here is a table of details from an invoice:

{rows}

For each row, copy its label and choose the field it gives:
invoice_number, invoice_date, due_date, currency, po_number (the buyer's order number), other."""


@dataclass(frozen=True)
class TableLabel:
    role: str
    columns: dict[int, str]  # item tables: what each column holds
    rows: list[str]  # item tables: the kind of every row
    fields: dict[int, str]  # document details: the field each row gives


def label_tables(tables: list[Table], ask: Ask) -> list[TableLabel]:
    """Label every table, in order."""
    return [_label_table(table, ask) for table in tables]


def _label_table(table: Table, ask: Ask) -> TableLabel:
    if not table.rows:
        return TableLabel("other", {}, [], {})
    answer = ask(_ROLE_PROMPT.format(rows=_numbered(table.rows[:_BATCH])),
                 _object({"description": {"type": "string"}, "role": _choice(_ROLES)}))
    role = _pick(answer.get("role"), _ROLES)
    if role == "line_items":
        rows = _row_kinds(table, ask)
        return TableLabel(role, _column_meanings(table, rows, ask), rows, {})
    if role == "document_details":
        return TableLabel(role, {}, [], _detail_fields(table, ask))
    return TableLabel(role, {}, [], {})


def _row_kinds(table: Table, ask: Ask) -> list[str]:
    kinds = ["other"] * len(table.rows)
    schema = _row_schema({"starts_with": {"type": "string"}, "kind": _choice(_KINDS)})
    for start in range(0, len(table.rows), _BATCH):
        batch = range(start, min(start + _BATCH, len(table.rows)))
        lines = "\n".join(
            f"row {i}: " + " | ".join(dict.fromkeys(_cut(cell, 50) for cell in table.rows[i]))
            for i in batch)
        for entry in ask(_ROW_PROMPT.format(rows=lines), schema).get("rows", []):
            if entry.get("row") in batch:
                kind = _pick(entry.get("kind"), _KINDS)
                kinds[entry["row"]] = "section_title" if kind == "section_heading" else kind
    return kinds


def _column_meanings(table: Table, kinds: list[str], ask: Ask) -> dict[int, str]:
    # Without a row of column titles, the first row is taken as one, unless it is an item
    # or one cell spanning the row, such as a section title.
    header = next((i for i, kind in enumerate(kinds) if kind == "column_header"),
                  None if kinds[0] == "item" or _collapsed(table.rows[0]) else 0)
    first = 0 if header is None else header + 1
    examples = [row for row, kind in zip(table.rows[first:], kinds[first:])
                if kind not in ("column_header", "section_subtotal") and not _collapsed(row)][:4]
    width = max(map(len, table.rows))
    lines = []
    for column in range(width):
        heading = "" if header is None else _cut(_cell(table.rows[header], column), 60)
        values = " ; ".join(_cut(_cell(row, column), 60) for row in examples)
        lines.append(f"column_{column}: heading '{heading}'; example values: {values}")
    answer = ask(_COLUMN_PROMPT.format(columns="\n".join(lines)),
                 _object({f"column_{c}": _choice(_COLUMNS) for c in range(width)}))
    return {c: answer[f"column_{c}"] for c in range(width)
            if answer.get(f"column_{c}") in _COLUMNS}


def _detail_fields(table: Table, ask: Ask) -> dict[int, str]:
    fields = dict.fromkeys(range(len(table.rows)), "other")
    schema = _row_schema({"label": {"type": "string"}, "field": _choice(_FIELDS)})
    for entry in ask(_FIELD_PROMPT.format(rows=_numbered(table.rows)), schema).get("rows", []):
        if entry.get("row") in fields:
            fields[entry["row"]] = _pick(entry.get("field"), _FIELDS)
    return fields


def _numbered(rows: list[list[str]]) -> str:
    """`row i: [j] cell | ...`, with a cell that spans the whole row written once."""
    return "\n".join(
        f"row {i}: " + " | ".join(
            f"[{j}] {_cut(cell, 60)}"
            for j, cell in enumerate(row[:1] if _collapsed(row) else row))
        for i, row in enumerate(rows))


def _collapsed(row: list[str]) -> bool:
    return len(set(row)) <= 1


def _cell(row: list[str], column: int) -> str:
    return row[column] if column < len(row) else ""


def _cut(text: str, length: int) -> str:
    return " ".join(text.split())[:length]  # a line break would look like a new row


def _pick(answer: object, allowed: list[str]) -> str:
    return answer if answer in allowed else "other"


def _choice(allowed: list[str]) -> dict:
    return {"type": "string", "enum": allowed}


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties)}


def _row_schema(properties: dict) -> dict:
    # `ask` returns a dict, so the array of rows sits inside an object.
    item = _object({"row": {"type": "integer"}, **properties})
    return _object({"rows": {"type": "array", "items": item}})
