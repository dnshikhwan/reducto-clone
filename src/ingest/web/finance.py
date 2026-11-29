"""Turn finished invoice jobs into expense records for the finance screen.

Amounts are the printed figures, never recomputed. Anything not printed stays None."""
import json
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pypdfium2
from docling.utils.locks import pypdfium2_lock

from ingest.numbers import mark_before, parse_number
from ingest.web.store import Job, JobStore

UNSPECIFIED = "UNSPECIFIED"
UNCATEGORIZED = "General / Uncategorized"
CHARGES = "Charges"

# English and Malay month names, in full and as usually shortened.
_MONTHS = {
    name: number
    for number, names in enumerate([
        "january jan januari", "february feb februari", "march mar mac", "april apr",
        "may mei", "june jun", "july jul julai", "august aug ogos ogo", "september sep sept",
        "october oct oktober okt", "november nov", "december dec disember dis",
    ], start=1)
    for name in names.split()
}
_YMD = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d{2})(?!\d)")
_DAY_MONTH = re.compile(
    r"(?<!\d)(\d{1,2})(?:st|nd|rd|th|hb)?[\s\-/]*([A-Za-z]+)\.?,?[\s\-/]*(\d{4}|\d{2})(?!\d)")
_MONTH_DAY = re.compile(
    r"(?<![A-Za-z])([A-Za-z]+)\.?\s*(\d{1,2})(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(\d{4})(?!\d)")

_CODES = frozenset(
    "USD SGD AUD MYR EUR GBP JPY CNY HKD TWD CAD NZD CHF INR IDR THB PHP VND KRW BND AED SAR "
    "QAR KWD BHD OMR ZAR BRL MXN SEK NOK DKK PLN CZK HUF RUB PKR BDT LKR NPR MMK KHR LAK"
    .split())
# Marks that name one currency. "Rs" and "kr" are shared by several, so they are left out.
_MARKS = {
    "RM": "MYR", "RMB": "CNY", "$": "USD", "US$": "USD", "S$": "SGD", "A$": "AUD",
    "AU$": "AUD", "C$": "CAD", "CA$": "CAD", "NZ$": "NZD", "HK$": "HKD", "NT$": "TWD",
    "R$": "BRL", "€": "EUR", "£": "GBP", "¥": "JPY", "￥": "JPY", "CN¥": "CNY", "₹": "INR",
    "RP": "IDR", "₩": "KRW", "₱": "PHP", "₫": "VND", "฿": "THB", "FR": "CHF", "SFR": "CHF",
}
_WORDS = {"RINGGIT": "MYR", "EURO": "EUR", "POUND STERLING": "GBP", "US DOLLAR": "USD",
          "SINGAPORE DOLLAR": "SGD"}
# The totals most likely to carry the invoice's own currency come first.
_MONEY_TOTALS = ("invoice_total", "balance_due", "net_total", "total_tax", "gross")


def parse_invoice_date(text: str | None) -> date | None:
    """The date written in `text`, or None. Numbers are read day first unless that cannot be."""
    if not text:
        return None
    if match := _YMD.search(text):
        return _date(*map(int, match.groups()))
    if match := _DMY.search(text):
        first, _, second, year = match.groups()
        day, month = int(first), int(second)
        if month > 12 >= day:
            day, month = month, day
        return _date(_year(year), month, day)
    for match in _DAY_MONTH.finditer(text):
        day, name, year = match.groups()
        if name.lower() in _MONTHS:
            return _date(_year(year), _MONTHS[name.lower()], int(day))
    for match in _MONTH_DAY.finditer(text):
        name, day, year = match.groups()
        if name.lower() in _MONTHS:
            return _date(int(year), _MONTHS[name.lower()], int(day))
    return None


def _year(text: str) -> int:
    return int(text) + (2000 if len(text) == 2 else 0)


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def normalize_currency(text: str | None) -> str | None:
    """The three-letter code for a currency written as a code, mark or name."""
    value = (text or "").strip().upper().rstrip(".")
    if not value:
        return None
    if value in _CODES:
        return value
    if value in _MARKS:
        return _MARKS[value]
    for word in re.findall(r"[A-Z]+", value):
        if word in _CODES:
            return word
    for name, code in _WORDS.items():
        if name in value:
            return code
    for word in value.replace("(", " ").replace(")", " ").split():
        if word.rstrip(".") in _MARKS:
            return _MARKS[word.rstrip(".")]
    return None


def expense_report(store: JobStore) -> dict:
    """Every finished invoice as an expense, newest first, with a summary per currency."""
    items = []
    for job in store.list():
        if job.state != "done":
            continue
        try:
            view = store.view(job.id)
        except (OSError, json.JSONDecodeError):
            continue
        if view is not None:
            items.append(_expense(job, view, store.folder(job.id) / f"source{job.suffix}"))
    items.sort(key=lambda i: (i["invoice_date_iso"], i["queued_at"]), reverse=True)
    return {"currencies": _summaries(items), "items": items}


def _expense(job: Job, view: dict, source: Path) -> dict:
    document = _texts(view.get("document", []))
    totals = _texts(view.get("totals", []))
    amounts = {name: parse_number(text) if text else None for name, text in totals.items()}

    raw_date = document.get("invoice_date")
    invoice_date = parse_invoice_date(raw_date)
    date_source = "invoice" if invoice_date else "uploaded"
    invoice_date = invoice_date or datetime.fromtimestamp(job.queued_at).date()

    charges = [
        amount for charge in view.get("charges", [])
        if (amount := parse_number(charge["value"]["text"] or "")) is not None
    ]
    discounts = amounts.get("discounts")

    return {
        "job_id": job.id,
        "file_name": job.name,
        "queued_at": job.queued_at,
        "verification_status": job.status or "unverified",
        "to_check": job.to_check or 0,
        "needs_review": job.status != "verified" or bool(job.to_check),
        "approval_status": job.approval_status,
        "invoice_number": document.get("invoice_number"),
        "vendor": document.get("vendor"),
        "customer": document.get("customer"),
        "po_number": document.get("po_number"),
        "invoice_date_raw": raw_date,
        "invoice_date_iso": invoice_date.isoformat(),
        "month": invoice_date.isoformat()[:7],
        "date_source": date_source,
        "currency": _currency(document, view, source),
        "net_total": _number(amounts.get("net_total")),
        "total_tax": _number(amounts.get("total_tax")),
        "invoice_total": _number(amounts.get("invoice_total")),
        # a reduction, however it was printed
        "discounts": _number(None if discounts is None else abs(discounts)),
        "charges_total": _number(sum(charges) if charges else None),
        "categories": _categories(view, charges, amounts.get("net_total")),
    }


def _texts(values: list[dict]) -> dict[str, str | None]:
    """`document.vendor` → `vendor`, with the printed text."""
    return {value["id"].split(".", 1)[1]: value["text"] for value in values}


def _line_values(view: dict, field: str) -> list[tuple[str | None, dict]]:
    return [
        (group.get("section"), value)
        for group in view.get("line_items", [])
        for value in group["values"]
        if value["id"].endswith(f".{field}")
    ]


def _categories(view: dict, charges: list[Decimal], net_total: Decimal | None) -> list[dict]:
    """Line net amounts by section heading, then the charges, in printed order."""
    sums: dict[str, Decimal] = {}
    for section, value in _line_values(view, "net_amount"):
        amount = parse_number(value["text"] or "")
        if amount is not None:
            name = section or UNCATEGORIZED
            sums[name] = sums.get(name, Decimal(0)) + amount
    if not sums and net_total is not None:
        sums[UNCATEGORIZED] = net_total
    if charges:
        sums[CHARGES] = sums.get(CHARGES, Decimal(0)) + sum(charges)
    return [{"name": name, "amount": _number(amount)} for name, amount in sums.items()]


def _currency(document: dict, view: dict, source: Path) -> str:
    """The printed currency field, or else the mark printed with the figures."""
    if code := normalize_currency(document.get("currency")):
        return code
    if code := normalize_currency(view.get("currency_mark")):
        return code
    figures = _money_values(view)
    for value in figures:
        text = value["text"]
        digits = re.search(r"\d", text)
        if digits and (code := normalize_currency(text[:digits.start()].strip(" -("))):
            return code
    # Results stored before `currency_mark` kept the figures without their marks.
    return _currency_from_pdf(figures, source) or UNSPECIFIED


def _money_values(view: dict) -> list[dict]:
    totals = {value["id"].split(".", 1)[1]: value for value in view.get("totals", [])}
    values = [totals[name] for name in _MONEY_TOTALS if name in totals]
    values += [value for _, value in _line_values(view, "net_amount")]
    return [value for value in values if value["text"]]


def _currency_from_pdf(figures: list[dict], source: Path) -> str | None:
    """The mark most often printed before these figures, read from the PDF's own text at
    each figure's position. Scans and images have no such text."""
    boxed = [value for value in figures if value.get("boxes")]
    if source.suffix != ".pdf" or not boxed or not source.is_file():
        return None
    found: Counter[str] = Counter()
    with pypdfium2_lock:
        try:
            document = pypdfium2.PdfDocument(source)
        except pypdfium2.PdfiumError:
            return None
        try:
            for value in boxed:
                box = value["boxes"][0]
                if not 1 <= box["page"] <= len(document):
                    continue
                page = document[box["page"] - 1]
                width, height = page.get_size()
                text = page.get_textpage().get_text_bounded(
                    left=box["x"] * width - 2,
                    bottom=height - (box["y"] + box["h"]) * height - 2,
                    right=(box["x"] + box["w"]) * width + 2,
                    top=height - box["y"] * height + 2,
                )
                if code := normalize_currency(mark_before(value["text"], text)):
                    found[code] += 1
        finally:
            document.close()
    return found.most_common(1)[0][0] if found else None


def _number(amount: Decimal | None) -> float | None:
    return None if amount is None else float(amount)


def _summaries(items: list[dict]) -> list[dict]:
    """One summary per currency, the most used first. Currencies are never added together."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["currency"], []).append(item)

    def total(group: list[dict], field: str) -> float:
        return float(sum(
            (Decimal(str(i[field])) for i in group if i[field] is not None), Decimal(0)))

    return [
        {
            "code": code,
            "count": len(group),
            "total_spend": total(group, "invoice_total"),
            "net_total": total(group, "net_total"),
            "total_tax": total(group, "total_tax"),
            "missing_total": sum(1 for i in group if i["invoice_total"] is None),
            "pending": sum(1 for i in group if i["approval_status"] == "pending"),
            "needs_review": sum(1 for i in group if i["needs_review"]),
        }
        for code, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]
