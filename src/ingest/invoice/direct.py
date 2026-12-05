"""Baseline direct-LLM invoice extractor: feeds Docling Markdown to the model and asks
for the full invoice JSON in one call, without cell copying or arithmetic verification."""
import html

from ingest.llm import Ask
from ingest.models import ParsedDocument

_DOC_FIELDS = ("vendor", "customer", "invoice_number", "invoice_date", "due_date",
               "currency", "po_number")
_LINE_FIELDS = ("description", "qty", "unit_price", "discount_pct", "net_amount", "tax_amount")
_TOTAL_FIELDS = ("net_total", "total_tax", "invoice_total")
_MAX_CHARS = 12000

_PROMPT = """Extract the invoice data from the document text below into JSON.
Rules:
- Copy values exactly as printed. Do not invent values.
- Use an empty string "" for any field not present on the invoice.
- For money and quantities, write the printed number (without currency symbols if possible, e.g. "1234.50").
- Include every billed line item (do not include section headings or subtotal rows as line items).

Document:
{text}"""

_SCHEMA = {
    "type": "object",
    "properties": {
        "document": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in _DOC_FIELDS},
            "required": list(_DOC_FIELDS),
        },
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {k: {"type": "string"} for k in _LINE_FIELDS},
                "required": list(_LINE_FIELDS),
            },
        },
        "totals": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in _TOTAL_FIELDS},
            "required": list(_TOTAL_FIELDS),
        },
    },
    "required": ["document", "line_items", "totals"],
}


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def extract_direct(doc: ParsedDocument, ask: Ask) -> dict:
    """Ask the local model to extract the entire invoice JSON directly from Markdown."""
    text = html.unescape(doc.markdown).replace("\\_", "_")[:_MAX_CHARS]
    if not text.strip():
        return _empty_form()
    answer = ask(_PROMPT.format(text=text), _SCHEMA)
    raw_doc = answer.get("document") if isinstance(answer.get("document"), dict) else {}
    raw_totals = answer.get("totals") if isinstance(answer.get("totals"), dict) else {}
    raw_items = answer.get("line_items") if isinstance(answer.get("line_items"), list) else []

    document = {k: _clean(raw_doc.get(k)) for k in _DOC_FIELDS}
    totals = {
        "gross": None,
        "discounts": None,
        "net_total": _clean(raw_totals.get("net_total")),
        "total_tax": _clean(raw_totals.get("total_tax")),
        "rounding": None,
        "invoice_total": _clean(raw_totals.get("invoice_total")),
        "deposit": None,
        "balance_due": None,
    }
    line_items = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        line_items.append({
            "line": None,
            "sku": None,
            "description": _clean(item.get("description")),
            "section": None,
            "qty": _clean(item.get("qty")),
            "uom": None,
            "unit_price": _clean(item.get("unit_price")),
            "discount_pct": _clean(item.get("discount_pct")),
            "net_amount": _clean(item.get("net_amount")),
            "tax_code": None,
            "tax_amount": _clean(item.get("tax_amount")),
        })

    return {
        "document": document,
        "line_items": line_items,
        "totals": totals,
        "charges": [],
        "tax_summary": [],
        "status": "unverified",  # direct LLM runs no arithmetic verification
        "checks": [],
        "unconfirmed": [],
        "unconfirmed_sources": [],
        "sources": {},  # direct LLM provides no cell/page provenance
        "section_subtotals": [],
        "notes": ["direct_llm"],
    }


def _empty_form() -> dict:
    return {
        "document": dict.fromkeys(_DOC_FIELDS),
        "line_items": [],
        "totals": dict.fromkeys(
            ("gross", "discounts", "net_total", "total_tax", "rounding",
             "invoice_total", "deposit", "balance_due")
        ),
        "charges": [],
        "tax_summary": [],
        "status": "unverified",
        "checks": [],
        "unconfirmed": [],
        "unconfirmed_sources": [],
        "sources": {},
        "section_subtotals": [],
        "notes": ["direct_llm"],
    }
