"""Convert a parsed document and standard invoice form into one neutral Facts structure."""
import html
import re
from dataclasses import dataclass

from ingest.models import Box, ParsedDocument

Cell = tuple[int, int, int]  # table, row, column

_DOCUMENT_FIELDS = (
    "invoice_number", "invoice_date", "due_date", "currency", "po_number", "vendor", "customer"
)
_LINE_FIELDS = (
    "line", "sku", "description", "section", "qty", "uom", "unit_price",
    "discount_pct", "net_amount", "tax_code", "tax_amount"
)
_TOTAL_FIELDS = (
    "gross", "discounts", "net_total", "total_tax", "rounding", "invoice_total",
    "deposit", "balance_due"
)
_TAX_FIELDS = ("code", "taxable", "rate", "tax")


@dataclass(frozen=True)
class PageBox:
    """Fractions of the page, measured from the top-left corner."""
    page: int
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Value:
    id: str
    text: str | None
    cell: Cell | None = None
    box: PageBox | None = None
    label: str | None = None


@dataclass(frozen=True)
class Check:
    rule: str
    status: str  # "passed" | "failed" | "unverified"
    detail: str
    cells: tuple[Cell, ...] = ()
    stated: Cell | None = None  # the printed result being compared


@dataclass
class Facts:
    status: str
    values: list[Value]
    checks: list[Check]
    unconfirmed: list[Cell]
    cell_boxes: dict[Cell, PageBox]
    raw_tables: list[list[list[str]]]
    model_error: str | None = None


def page_box(box: Box | None, page: int, size: tuple[float, float] | None) -> PageBox | None:
    if box is None or not size or size[0] <= 0 or size[1] <= 0:
        return None
    width, height = size
    if box.origin == "BOTTOMLEFT":
        top = height - box.top
        bottom = height - box.bottom
    else:
        top = box.top
        bottom = box.bottom
    if top > bottom:
        top, bottom = bottom, top
    left, right = (box.left, box.right) if box.left <= box.right else (box.right, box.left)
    return PageBox(
        page=page,
        x=round(left / width, 6),
        y=round(top / height, 6),
        w=round((right - left) / width, 6),
        h=round((bottom - top) / height, 6),
    )


def _box_from_dict(raw: dict | None) -> Box | None:
    if not raw:
        return None
    return Box(raw["left"], raw["top"], raw["right"], raw["bottom"], raw["origin"])


def _cell_boxes(doc: ParsedDocument, form: dict) -> dict[Cell, PageBox]:
    boxes: dict[Cell, PageBox] = {}
    for t, table in enumerate(doc.tables):
        size = doc.page_sizes.get(table.page)
        if not table.cell_boxes or not size:
            continue
        for r, row in enumerate(table.cell_boxes):
            for c, box in enumerate(row):
                pb = page_box(box, table.page, size)
                if pb is not None:
                    boxes[(t, r, c)] = pb

    def record_source(src: dict):
        cell = (src["table"], src["row"], src["column"])
        if cell not in boxes and src.get("bbox"):
            pb = page_box(_box_from_dict(src["bbox"]), src["page"], doc.page_sizes.get(src["page"]))
            if pb is not None:
                boxes[cell] = pb

    for src in form.get("sources", {}).values():
        record_source(src)
    for check in form.get("checks", []):
        for src in check.get("figures", []):
            record_source(src)
    for src in form.get("unconfirmed_sources", []):
        record_source(src)
    return boxes


def _text_box(doc: ParsedDocument, phrase: str | None,
              cell_boxes: dict[Cell, PageBox] | None = None) -> PageBox | None:
    if not phrase:
        return None
    left = r"(?<!\w)" if re.match(r"\w", phrase[0]) else ""
    right = r"(?!\w)" if re.match(r"\w", phrase[-1]) else ""
    pattern = re.compile(rf"{left}{re.escape(phrase)}{right}")
    for block in doc.texts:
        cleaned = html.unescape(block.text).replace("\\_", "_")
        if pattern.search(cleaned):
            return page_box(block.bbox, block.page, doc.page_sizes.get(block.page))
    if cell_boxes:
        for t, table in enumerate(doc.tables):
            for r, row in enumerate(table.rows):
                for c, cell in enumerate(row):
                    if pattern.search(cell) and (t, r, c) in cell_boxes:
                        return cell_boxes[(t, r, c)]
    return None


def facts_from(doc: ParsedDocument, form: dict) -> Facts:
    cell_boxes = _cell_boxes(doc, form)
    sources = form.get("sources", {})
    values: list[Value] = []

    def add(value_id: str, text: str | None, label: str | None = None):
        cell: Cell | None = None
        box: PageBox | None = None
        if value_id in sources:
            src = sources[value_id]
            cell = (src["table"], src["row"], src["column"])
            box = cell_boxes.get(cell)
        elif value_id.startswith("document.") and text:
            box = _text_box(doc, text, cell_boxes)
        values.append(Value(id=value_id, text=text, cell=cell, box=box, label=label))

    document = form.get("document", {})
    for name in _DOCUMENT_FIELDS:
        add(f"document.{name}", document.get(name))

    for i, item in enumerate(form.get("line_items", [])):
        for name in _LINE_FIELDS:
            add(f"line_items.{i}.{name}", item.get(name))

    totals = form.get("totals", {})
    for name in _TOTAL_FIELDS:
        add(f"totals.{name}", totals.get(name))

    for i, charge in enumerate(form.get("charges", [])):
        add(f"charges.{i}.amount", charge.get("amount"), label=charge.get("label"))

    for i, row in enumerate(form.get("tax_summary", [])):
        for name in _TAX_FIELDS:
            add(f"tax_summary.{i}.{name}", row.get(name))

    checks: list[Check] = []
    for raw in form.get("checks", []):
        cells = tuple((f["table"], f["row"], f["column"]) for f in raw.get("figures", []))
        stated = (
            (raw["table"], raw["row"], raw["column"])
            if None not in (raw.get("table"), raw.get("row"), raw.get("column"))
            else None
        )
        checks.append(Check(
            rule=raw["rule"],
            status=raw["status"],
            detail=raw["detail"],
            cells=cells,
            stated=stated,
        ))

    unconfirmed = [
        (src["table"], src["row"], src["column"])
        for src in form.get("unconfirmed_sources", [])
    ]

    return Facts(
        status=form.get("status", "unverified"),
        values=values,
        checks=checks,
        unconfirmed=unconfirmed,
        cell_boxes=cell_boxes,
        raw_tables=[table.rows for table in doc.tables],
        model_error=None,
    )


def facts_without_model(doc: ParsedDocument, reason: str) -> Facts:
    return Facts(
        status="unverified",
        values=[],
        checks=[],
        unconfirmed=[],
        cell_boxes={},
        raw_tables=[table.rows for table in doc.tables],
        model_error=reason,
    )
