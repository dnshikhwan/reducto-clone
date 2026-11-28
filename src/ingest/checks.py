"""Arithmetic checks that find wrong or missing numbers without knowing the answers."""
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Literal

from ingest.models import ParsedDocument, Source, Table
from ingest.numbers import parse_number


class CheckStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class CheckResult:
    rule: str
    status: CheckStatus
    column: int | None
    row: int | None
    detail: str
    # Filled by the invoice checks of `ingest.invoice`: the table `row` and `column` are
    # in, and where every figure the check used was read.
    table: int | None = None
    figures: tuple[Source, ...] = ()


def table_status(results: list[CheckResult]) -> CheckStatus:
    statuses = {result.status for result in results}
    if CheckStatus.FAILED in statuses:
        return CheckStatus.FAILED
    if CheckStatus.UNVERIFIED in statuses or not statuses:
        return CheckStatus.UNVERIFIED
    return CheckStatus.PASSED


_TOTAL = re.compile(r"(grand\s+total|sub-?total|total|jumlah)\b", re.IGNORECASE)
_VALUE_HEADING = re.compile(r"20\d\d|\b(amount|jumlah|total)\b", re.IGNORECASE)
_OTHER_HEADING = re.compile(r"\b(note|nota|no|qty|kuantiti|unit price|harga)\b", re.IGNORECASE)
_YEAR = re.compile(r"(19|20)\d\d")


def _cell(row: list[str], column: int) -> str:
    return row[column].strip() if column < len(row) else ""


def _label(row: list[str]) -> str:
    return next((cell.strip() for cell in row if re.search(r"[A-Za-z]", cell)), "")


def _is_value(text: str) -> bool:
    return parse_number(text) is not None and not _YEAR.fullmatch(text.strip())


# Invoice summary labels must be the whole cell, so that items such as
# "Tax advisory services" or "Total station survey kit" stay ordinary lines.
_SUFFIX = r"(\s*\([^)]*\))?\s*(rm)?\s*:?"
_SUBTOTAL = re.compile(r"(sub[\s-]?total|jumlah kecil)" + _SUFFIX, re.IGNORECASE)
_GRAND = re.compile(
    r"(grand total|total|jumlah)(\s+(amount|payable|due|keseluruhan|besar))*" + _SUFFIX,
    re.IGNORECASE)
_ADJUSTMENT = re.compile(
    r"(sst|gst|tax|service tax|sales tax|cukai|service charge|rounding( adjustment)?"
    r"|pembundaran|discount|diskaun)(\s*@?\s*\(?\d+(\.\d+)?\s*%\)?)?" + _SUFFIX, re.IGNORECASE)
_AMOUNT_HEADING = re.compile(r"\b(amount|amaun|jumlah)\b", re.IGNORECASE)


def check_invoice(table: Table, tolerance: Decimal = Decimal("0.05")) -> list[CheckResult]:
    """Check line amounts against the subtotal, and the subtotal against the grand total."""
    if not table.rows:
        return []
    header = table.rows[0]
    column = next(
        (c for c in reversed(range(len(header))) if _AMOUNT_HEADING.search(header[c])),
        max(map(len, table.rows)) - 1)

    results: list[CheckResult] = []
    lines, adjustments = Decimal(0), Decimal(0)
    subtotal: tuple[int, Decimal | None] | None = None
    grand: tuple[int, Decimal | None] | None = None
    for index, row in enumerate(table.rows[1:], 1):
        label, text = _label(row), _cell(row, column)
        value = parse_number(text)
        if value is None and text:
            results.append(CheckResult("unreadable", CheckStatus.FAILED, column, index,
                                       f"unreadable value {text!r}"))
        if _GRAND.fullmatch(label):
            grand = (index, value)
            break
        if _SUBTOTAL.fullmatch(label):
            subtotal = (index, value)
        elif match := _ADJUSTMENT.fullmatch(label):
            amount = value or Decimal(0)
            is_discount = match.group(1).lower() in ("discount", "diskaun")
            adjustments += -abs(amount) if is_discount else amount
        elif subtotal is None:
            lines += value or Decimal(0)

    def compare(rule: str, stated: tuple[int, Decimal | None] | None, expected: Decimal):
        if stated is None or stated[1] is None:
            row = stated[0] if stated else None
            results.append(CheckResult(rule, CheckStatus.UNVERIFIED, column, row,
                                       "stated figure is missing"))
            return
        ok = abs(stated[1] - expected) <= tolerance
        results.append(CheckResult(rule, CheckStatus.PASSED if ok else CheckStatus.FAILED,
                                   column, stated[0], f"stated {stated[1]}, computed {expected}"))

    if subtotal:
        compare("lines_subtotal", subtotal, lines)
    base = subtotal[1] if subtotal and subtotal[1] is not None else lines
    compare("grand_total", grand, base + adjustments)
    return results


def check_statement(table: Table, tolerance: Decimal = Decimal("2")) -> list[CheckResult]:
    """Check that the rows of each value column add up to the stated totals."""
    rows = table.rows
    if not rows:
        return []
    width = max(map(len, rows))
    candidates = [c for c in range(width) if not _OTHER_HEADING.search(_cell(rows[0], c))]
    start = 0
    while start < len(rows) and not any(_is_value(_cell(rows[start], c)) for c in candidates):
        start += 1
    body = list(enumerate(rows))[start:]
    totals = {i for i, row in body if _TOTAL.match(_label(row))}

    results = [
        CheckResult("unlabelled_row", CheckStatus.UNVERIFIED, None, i,
                    "row has no label, so it may be a total that was lost")
        for i, row in body if not _label(row)]
    for column in candidates:
        heading = " ".join(_cell(row, column) for row in rows[:start])
        if _OTHER_HEADING.search(heading):
            continue
        # any column holding numbers is checked, so a lost total cannot skip it
        if _VALUE_HEADING.search(heading) or any(
                parse_number(_cell(row, column)) is not None for _, row in body):
            results += _check_column(body, totals, column, tolerance)
    return results


def _check_column(body, totals: set[int], column: int, tolerance: Decimal) -> list[CheckResult]:
    results: list[CheckResult] = []
    pending: list[Decimal] = []
    subtotals: list[Decimal] = []

    def report(status: CheckStatus, row: int | None, detail: str):
        results.append(CheckResult("column_total", status, column, row, detail))

    for index, row in body:
        text = _cell(row, column)
        value = parse_number(text)
        if value is None and text:
            report(CheckStatus.FAILED, index, f"unreadable value {text!r}")
        if index not in totals:
            if value is not None:
                pending.append(value)
            continue
        if value is None:
            report(CheckStatus.UNVERIFIED, index, "total is missing")
            subtotals.append(sum(pending, Decimal(0)))
            pending = []
            continue
        added = sum(pending, Decimal(0))
        # a grand total may cover only the latest subtotals ("Total liabilities")
        start = next((k for k in range(len(subtotals))
                      if abs(sum(subtotals[k:], added) - value) <= tolerance), None)
        # a stated total with nothing to add must still be compared (lost column)
        if (pending or not subtotals) and abs(added - value) <= tolerance:
            report(CheckStatus.PASSED, index, f"rows add up to {value}")
            subtotals.append(value)
        elif start is not None:
            report(CheckStatus.PASSED, index, f"subtotals add up to {value}")
            subtotals[start:] = [value]
        else:
            expected = added if pending or not subtotals else sum(subtotals, added)
            report(CheckStatus.FAILED, index, f"stated {value}, rows add up to {expected}")
            subtotals.append(value)
        pending = []
    if pending:
        report(CheckStatus.UNVERIFIED, None, "rows with no total after them")
    return results


DocType = Literal["invoice", "statement"]


def check_document(doc: ParsedDocument, doc_type: DocType) -> tuple[str, list[list[CheckResult]]]:
    """Return the document status and the check results for each table."""
    check = check_invoice if doc_type == "invoice" else check_statement
    results = [check(table) for table in doc.tables]
    statuses = [table_status(r) for r in results]
    if CheckStatus.FAILED in statuses:
        return "low_confidence", results  # no fallback exists yet to retry with
    if CheckStatus.UNVERIFIED in statuses or not statuses:
        return "unverified", results
    return "verified", results
