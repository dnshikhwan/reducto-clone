"""Build the dashboard result view: findings, figure outcomes, and page highlights."""
from collections import Counter

from ingest.invoice.completeness import OPTIONAL, REQUIRED, missing_fields
from ingest.numbers import mark_before
from ingest.web.facts import Cell, Check, Facts, PageBox, Value

_DOCUMENT_FIELDS: tuple[tuple[str, str], ...] = (
    ("document.invoice_number", "Invoice number"),
    ("document.invoice_date", "Invoice date"),
    ("document.due_date", "Due date"),
    ("document.currency", "Currency"),
    ("document.po_number", "PO number"),
    ("document.vendor", "Vendor"),
    ("document.customer", "Customer"),
)

_TOTAL_FIELDS: tuple[tuple[str, str], ...] = (
    ("totals.gross", "Gross"),
    ("totals.discounts", "Discounts"),
    ("totals.net_total", "Net total"),
    ("totals.total_tax", "Total tax"),
    ("totals.rounding", "Rounding"),
    ("totals.invoice_total", "Grand total"),
    ("totals.deposit", "Deposit"),
    ("totals.balance_due", "Balance due"),
)

_LINE_FIELD_LABELS: dict[str, str] = {
    "line": "Line",
    "sku": "SKU",
    "description": "Description",
    "section": "Section",
    "qty": "Quantity",
    "uom": "Unit",
    "unit_price": "Unit price",
    "discount_pct": "Discount %",
    "net_amount": "Net amount",
    "tax_code": "Tax code",
    "tax_amount": "Tax amount",
}

_TAX_FIELD_LABELS: dict[str, str] = {
    "code": "Code",
    "taxable": "Taxable",
    "rate": "Rate %",
    "tax": "Tax",
}

FIELD_LABELS: dict[str, str] = dict(_DOCUMENT_FIELDS) | dict(_TOTAL_FIELDS)

RULE_WORDING: dict[str, str] = {
    "unreadable": "A figure on the invoice could not be read",
    "line_net": "Quantity × price less discount is not the net amount",
    "line_tax": "Line tax does not match the net amount and tax rate",
    "section_subtotal": "Section items do not add up to the section subtotal",
    "line_numbers": "Line numbers are not in unbroken order",
    "tax_taxable": "Items for this tax code do not add up to the taxable amount",
    "tax_rate": "Taxable amount × tax rate does not match the tax amount",
    "blank_total": "A totals row has no figure",
    "net_total": "Line item net amounts do not add up to the net total",
    "gross": "Items before discounts and discount row do not match the gross total",
    "invoice_total": "Net total, tax and charges do not add up to the grand total",
    "balance_due": "Grand total and deposit do not add up to the balance due",
    "tax_total": "Tax amounts do not add up to the total tax",
    "model": "The model was unavailable",
}


def _box_dict(box: PageBox) -> dict:
    return {"page": box.page, "x": box.x, "y": box.y, "w": box.w, "h": box.h}


def _highlight_dict(box: PageBox, primary: bool) -> dict:
    return _box_dict(box) | {"primary": primary}


def _line_names_by_row(values: list[Value]) -> dict[tuple[int, int], str]:
    """Map (table, row) of each line item to its printed line number or 1-based position."""
    rows_for_index: dict[int, set[tuple[int, int]]] = {}
    printed_line: dict[int, str] = {}
    for v in values:
        if not v.id.startswith("line_items."):
            continue
        _, idx_str, field = v.id.split(".", 2)
        idx = int(idx_str)
        if field == "line" and v.text:
            printed_line[idx] = v.text
        if v.cell is not None and field != "section":
            rows_for_index.setdefault(idx, set()).add((v.cell[0], v.cell[1]))
    mapping: dict[tuple[int, int], str] = {}
    for idx, table_rows in rows_for_index.items():
        name = printed_line.get(idx, str(idx + 1))
        for tr in table_rows:
            mapping[tr] = name
    return mapping


def _wording_for_check(check: Check, line_by_row: dict[tuple[int, int], str]) -> str:
    base = RULE_WORDING.get(check.rule) or check.rule.replace("_", " ")
    target_rows = []
    if check.stated is not None and (check.stated[0], check.stated[1]) in line_by_row:
        target_rows = [(check.stated[0], check.stated[1])]
    elif check.rule in ("line_net", "line_tax", "unreadable"):
        target_rows = list(dict.fromkeys(
            (c[0], c[1]) for c in check.cells if (c[0], c[1]) in line_by_row
        ))
    if len(target_rows) == 1:
        line_name = line_by_row[target_rows[0]]
        lowered = base[0].lower() + base[1:] if base else base
        return f"Line {line_name}: {lowered}"
    return base


def _check_highlights(check: Check, cell_boxes: dict[Cell, PageBox]) -> list[dict]:
    highlights: list[dict] = []
    seen: set[Cell] = set()
    for cell in check.cells:
        if cell in seen:
            continue
        seen.add(cell)
        if cell in cell_boxes:
            highlights.append(_highlight_dict(cell_boxes[cell], primary=(cell == check.stated)))
    if check.stated is not None and check.stated not in seen and check.stated in cell_boxes:
        highlights.append(_highlight_dict(cell_boxes[check.stated], primary=True))
    return highlights


def _unconfirmed_finding(
    cell: Cell,
    by_cell: dict[Cell, Value],
    cell_boxes: dict[Cell, PageBox],
    raw_tables: list[list[list[str]]],
) -> dict:
    val = by_cell.get(cell)
    cell_text = val.text if val and val.text else None
    if not cell_text:
        t, r, c = cell
        if t < len(raw_tables) and r < len(raw_tables[t]) and c < len(raw_tables[t][r]):
            cell_text = raw_tables[t][r][c].strip()
    if cell_text:
        text = f"Figure {cell_text} could not be checked"
    else:
        text = "A figure on the invoice could not be checked"
    detail = f"Table {cell[0] + 1}, row {cell[1] + 1}, column {cell[2] + 1} was not confirmed by any sum"
    highlights = [_highlight_dict(cell_boxes[cell], primary=True)] if cell in cell_boxes else []
    return {
        "text": text,
        "detail": detail,
        "optional": False,
        "highlights": highlights,
    }


def _label_for_id(value: Value) -> str:
    if value.label:
        return value.label
    if value.id in FIELD_LABELS:
        return FIELD_LABELS[value.id]
    parts = value.id.split(".")
    if len(parts) == 3 and parts[0] == "line_items":
        return _LINE_FIELD_LABELS.get(parts[2], parts[2].replace("_", " ").capitalize())
    if len(parts) == 3 and parts[0] == "tax_summary":
        return _TAX_FIELD_LABELS.get(parts[2], parts[2].replace("_", " ").capitalize())
    return parts[-1].replace("_", " ").capitalize()


def _currency_mark(facts: Facts) -> str | None:
    """The currency mark most often printed with the money figures. The stored figures lose
    it, and not every invoice has a currency field."""
    found: Counter[str] = Counter()
    for value in facts.values:
        money = value.id.startswith(("totals.", "charges.")) or value.id.endswith(
            (".unit_price", ".net_amount", ".tax_amount"))
        if not money or not value.text or value.cell is None:
            continue
        t, r, c = value.cell
        if t < len(facts.raw_tables) and r < len(facts.raw_tables[t]) and (
                c < len(facts.raw_tables[t][r])):
            if mark := mark_before(value.text, facts.raw_tables[t][r][c]):
                found[mark] += 1
    return found.most_common(1)[0][0] if found else None


def build_view(facts: Facts) -> dict:
    by_id: dict[str, Value] = {v.id: v for v in facts.values}
    by_cell: dict[Cell, Value] = {v.cell: v for v in facts.values if v.cell is not None}

    failed_cells: set[Cell] = {
        cell for check in facts.checks if check.status == "failed" for cell in check.cells
    }
    passed_cells: set[Cell] = {
        cell for check in facts.checks if check.status == "passed" for cell in check.cells
    }
    unverified_cells: set[Cell] = {
        cell for check in facts.checks if check.status == "unverified" for cell in check.cells
    }
    unconfirmed_set: set[Cell] = set(facts.unconfirmed)

    def value_outcome(v: Value) -> str:
        if facts.model_error is not None:
            return "not_checked"
        if v.cell is not None and v.cell in failed_cells:
            return "failed"
        if v.text is None or v.text == "":
            return "not_found"
        if v.cell is not None and v.cell in passed_cells and v.cell not in unconfirmed_set:
            return "passed"
        return "not_checked"

    def view_value(v: Value, label: str | None = None) -> dict:
        text = None if facts.model_error is not None else v.text
        boxes = [_box_dict(v.box)] if v.box is not None and facts.model_error is None else []
        return {
            "id": v.id,
            "label": label or _label_for_id(v),
            "text": text,
            "outcome": value_outcome(v),
            "boxes": boxes,
        }

    not_found: list[dict] = []
    doesnt_add_up: list[dict] = []
    couldnt_check: list[dict] = []

    if facts.model_error is not None:
        couldnt_check.append({
            "text": "The model was unavailable",
            "detail": facts.model_error,
            "optional": False,
            "highlights": [],
        })
    else:
        value_texts = {v.id: v.text for v in facts.values}
        for field_id, is_optional in missing_fields(value_texts):
            label = FIELD_LABELS.get(field_id, field_id)
            text = f"{label} (optional, not counted)" if is_optional else label
            not_found.append({
                "text": text,
                "detail": "Not found on the invoice",
                "optional": is_optional,
                "highlights": [],
            })

        line_by_row = _line_names_by_row(facts.values)
        for check in facts.checks:
            if check.status == "failed":
                doesnt_add_up.append({
                    "text": _wording_for_check(check, line_by_row),
                    "detail": check.detail,
                    "optional": False,
                    "highlights": _check_highlights(check, facts.cell_boxes),
                })
            elif check.status == "unverified":
                couldnt_check.append({
                    "text": _wording_for_check(check, line_by_row),
                    "detail": check.detail,
                    "optional": False,
                    "highlights": _check_highlights(check, facts.cell_boxes),
                })

        covered = failed_cells | unverified_cells
        for cell in facts.unconfirmed:
            if cell not in covered:
                couldnt_check.append(
                    _unconfirmed_finding(cell, by_cell, facts.cell_boxes, facts.raw_tables)
                )

        has_line_items = any(v.id.startswith("line_items.") for v in facts.values)
        if facts.status != "verified" and not doesnt_add_up and not couldnt_check:
            text = (
                "No line items could be checked"
                if not has_line_items
                else "The result could not be verified"
            )
            couldnt_check.append({
                "text": text,
                "detail": f"Invoice status is {facts.status}.",
                "optional": False,
                "highlights": [],
            })

    to_check = sum(
        1
        for group in (not_found, doesnt_add_up, couldnt_check)
        for finding in group
        if not finding["optional"]
    )

    required_values = [
        view_value(by_id.get(fid, Value(id=fid, text=None)), FIELD_LABELS[fid])
        for fid in (*REQUIRED, *OPTIONAL)
    ]
    document_values = [
        view_value(by_id.get(fid, Value(id=fid, text=None)), label)
        for fid, label in _DOCUMENT_FIELDS
    ]
    totals_values = [
        view_value(by_id.get(fid, Value(id=fid, text=None)), label)
        for fid, label in _TOTAL_FIELDS
    ]

    line_indices = sorted({
        int(v.id.split(".")[1])
        for v in facts.values
        if v.id.startswith("line_items.")
    })
    line_items = []
    for idx in line_indices:
        sec_val = by_id.get(f"line_items.{idx}.section")
        section = sec_val.text if sec_val else None
        item_values = [
            view_value(by_id[f"line_items.{idx}.{field}"], label)
            for field, label in _LINE_FIELD_LABELS.items()
            if f"line_items.{idx}.{field}" in by_id
        ]
        line_items.append({"section": section, "values": item_values})

    charge_indices = sorted({
        int(v.id.split(".")[1])
        for v in facts.values
        if v.id.startswith("charges.")
    })
    charges = []
    for idx in charge_indices:
        cval = by_id[f"charges.{idx}.amount"]
        label = cval.label or f"Charge {idx + 1}"
        charges.append({"label": label, "value": view_value(cval, label)})

    tax_indices = sorted({
        int(v.id.split(".")[1])
        for v in facts.values
        if v.id.startswith("tax_summary.")
    })
    tax_summary = []
    for idx in tax_indices:
        row_values = [
            view_value(by_id[f"tax_summary.{idx}.{field}"], label)
            for field, label in _TAX_FIELD_LABELS.items()
            if f"tax_summary.{idx}.{field}" in by_id
        ]
        tax_summary.append(row_values)

    return {
        "status": facts.status,
        "model_error": facts.model_error,
        "to_check": to_check,
        "currency_mark": _currency_mark(facts),
        "findings": {
            "not_found": not_found,
            "doesnt_add_up": doesnt_add_up,
            "couldnt_check": couldnt_check,
        },
        "required": required_values,
        "document": document_values,
        "totals": totals_values,
        "line_items": line_items,
        "charges": charges,
        "tax_summary": tax_summary,
        "raw_tables": facts.raw_tables if facts.model_error is not None else [],
    }
