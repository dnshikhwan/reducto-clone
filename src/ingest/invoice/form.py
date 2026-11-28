"""Write what was read and checked as one standard form, whatever the invoice's layout.

Only printed values are stored: a field that was not found is None, and money is written as
a string with the decimals it was printed with. `sources` says which cell each value was
copied from, keyed like "totals.invoice_total" or "line_items.0.net_amount"."""
import html
import re
from dataclasses import asdict
from decimal import Decimal

from ingest.checks import CheckResult, model_unavailable
from ingest.invoice.labels import TableLabel, label_tables
from ingest.invoice.verify import InvoiceResult, verify_invoice
from ingest.llm import Ask
from ingest.models import ParsedDocument, Source, Table, source_of

_DETAIL_FIELDS = ("invoice_number", "invoice_date", "due_date", "currency", "po_number")
_NAME_FIELDS = ("vendor", "customer")
_LINE_FIELDS = ("line", "sku", "description", "section", "qty", "uom", "unit_price",
                "discount_pct", "net_amount", "tax_code", "tax_amount")
_TOTAL_FIELDS = ("gross", "discounts", "net_total", "total_tax", "rounding", "invoice_total",
                 "deposit", "balance_due")
_TAX_FIELDS = ("taxable", "rate", "tax")
_START = 1500  # the names are looked for in this much of the page text

_NAME_PROMPT = """Here is the start of an invoice:

{text}

Copy, word for word, the name of the vendor (the business that issued the invoice) and of the customer (the business billed). Answer with an empty string for one that is not written there."""

Sources = dict[str, Source]


def process_invoice(doc: ParsedDocument, ask: Ask) -> dict:
    """Label, check and write one invoice. A `ModelError` is left for the caller."""
    labels = label_tables(doc.tables, ask)
    return standard_form(doc, labels, verify_invoice(doc.tables, labels), ask)


def unavailable_form(reason: str) -> dict:
    """The form of an invoice that no model could label: nothing read, and why."""
    return _form(checks=[_check(model_unavailable(reason))])


def standard_form(doc: ParsedDocument, labels: list[TableLabel], result: InvoiceResult,
                  ask: Ask) -> dict:
    """The invoice in the standard form, as plain JSON values."""
    sources: Sources = {}
    document = _details(doc.tables, labels, sources) | _names(doc.markdown, ask)

    line_items = []
    for i, item in enumerate(result.items.items):
        line_items.append({name: _written(getattr(item, name)) for name in _LINE_FIELDS})
        sources |= {f"line_items.{i}.{name}": source for name, source in item.sources.items()}

    subtotals = []
    for i, subtotal in enumerate(result.items.subtotals):
        subtotals.append({"stated": _written(subtotal.stated), "items": list(subtotal.items)})
        if subtotal.stated is not None:
            sources[f"section_subtotals.{i}.stated"] = subtotal.stated_source

    found = result.totals
    totals = {name: _written(getattr(found, name)) for name in _TOTAL_FIELDS}
    if "deposit" not in found.sources:
        totals["deposit"] = None  # added up from several rows, so printed nowhere
    sources |= {f"totals.{name}": source for name, source in found.sources.items()}
    sources |= {f"charges.{i}.amount": source for i, source in enumerate(found.charge_sources)}

    tax_summary = []
    for i, row in enumerate(result.tax_summary):
        tax_summary.append({"code": row.code or None}
                           | {name: _written(getattr(row, name)) for name in _TAX_FIELDS})
        sources |= {f"tax_summary.{i}.{name}": source for name, source in row.sources.items()}

    return _form(
        document=document, line_items=line_items, totals=totals,
        charges=[{"label": label, "amount": _written(amount)} for label, amount in found.charges],
        tax_summary=tax_summary, status=result.status,
        checks=[_check(check) for check in result.checks], unconfirmed=list(result.unconfirmed),
        unconfirmed_sources=[asdict(source) for source in result.unconfirmed_sources],
        sources={key: asdict(source) for key, source in sources.items()},
        section_subtotals=subtotals, notes=list(result.items.notes))


def _form(**parts) -> dict:
    """Every key of the form, empty unless given."""
    return {
        "document": dict.fromkeys((*_DETAIL_FIELDS, *_NAME_FIELDS)), "line_items": [],
        "totals": dict.fromkeys(_TOTAL_FIELDS), "charges": [], "tax_summary": [],
        "status": "unverified", "checks": [], "unconfirmed": [], "unconfirmed_sources": [],
        "sources": {}, "section_subtotals": [], "notes": []} | parts


def _details(tables: list[Table], labels: list[TableLabel], sources: Sources) -> dict:
    """The fields of the details tables, as the model labelled their rows."""
    values = dict.fromkeys(_DETAIL_FIELDS)
    for t, (table, label) in enumerate(zip(tables, labels)):
        if label.role != "document_details":
            continue
        for r, name in sorted(label.fields.items()):
            if name not in values or values[name] is not None:
                continue
            found = _beside_label(table.rows[r])
            if found:
                column, values[name] = found
                sources[f"document.{name}"] = source_of(tables, t, r, column)
    return values


def _beside_label(row: list[str]) -> tuple[int, str] | None:
    """The column and text of the one value beside a row's label. With none or several,
    which one belongs to the label would be a guess."""
    cells = [cell.strip() for cell in row]
    label = next((c for c, cell in enumerate(cells) if cell), len(cells))
    values: dict[str, int] = {}
    for column in range(label + 1, len(cells)):
        text = cells[column].removeprefix(":").strip()
        if text and cells[column] != cells[label]:
            values.setdefault(text, column)
    if len(values) != 1:
        return None
    (text, column), = values.items()
    return column, text


def _names(markdown: str, ask: Ask) -> dict:
    """The vendor and customer. The model picks each phrase; it is kept only if the start of
    the page text has it word for word."""
    # Docling's Markdown escapes "&" and "_", which the page does not print.
    text = html.unescape(markdown).replace("\\_", "_")[:_START]
    if not text.strip():
        return dict.fromkeys(_NAME_FIELDS)
    schema = {"type": "object", "properties": {name: {"type": "string"} for name in _NAME_FIELDS},
              "required": list(_NAME_FIELDS)}
    answer = ask(_NAME_PROMPT.format(text=text), schema)
    names = {}
    for name in _NAME_FIELDS:
        phrase = str(answer.get(name) or "").strip()
        written = phrase and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text)
        names[name] = phrase if written else None
    return names


def _check(check: CheckResult) -> dict:
    return asdict(check) | {"status": check.status.value,
                            "figures": [asdict(source) for source in check.figures]}


def _written(value: Decimal | str | None) -> str | None:
    return format(value, "f") if isinstance(value, Decimal) else value
