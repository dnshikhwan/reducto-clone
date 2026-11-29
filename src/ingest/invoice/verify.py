"""Check what was copied from an invoice and decide its status.

Every check lists where each figure it used was read. A figure is confirmed only by a
passing check that would have noticed a change to it; the rest are listed as unconfirmed.
So a figure failed if any check using it failed, else passed if it is not unconfirmed,
else was not checked."""
import re
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from ingest.checks import CheckResult, CheckStatus, table_status
from ingest.invoice.items import (
    _DAMAGED, _TRAILING, Item, Items, _at, _collapsed, _has_digit, _is_figure, _is_heading,
    _percent, read_items)
from ingest.invoice.labels import TableLabel
from ingest.invoice.totals import Totals, find_totals
from ingest.models import Source, Table, source_of
from ingest.numbers import CURRENCY, parse_number

_LINE_TOLERANCE = Decimal("0.01")
_TOLERANCE = Decimal("0.05")  # for sums
_CENT = Decimal("0.01")
_MAX_CHARGES = 6  # more than this are not tried in subsets
_LINE_NUMBER = re.compile(r"(\d+)\.?")
# a word that is an amount of money, even one read badly; not a date such as 01.01.2030
_AMOUNT = re.compile(
    rf"(?<!\S)(?:[-($]*(?:{CURRENCY})[-($]*|[-($]+)?\d[\dOolI,]*\.[\dOo]{{2}}\)?(?!\S)",
    re.IGNORECASE,
)
_ITEM_FIGURES = ("qty", "unit_price", "discount_pct", "net_amount", "tax_amount")
_ITEM_TEXTS = ("line", "sku", "description", "section", "uom", "tax_code")
_TEXT_COLUMNS = ("description", "product_code", "unit_of_measure", "tax_code", "line_number")


@dataclass(frozen=True)
class TaxRow:
    code: str
    taxable: Decimal | None
    rate: Decimal | None
    tax: Decimal | None
    sources: dict[str, Source] = field(default_factory=dict)  # by field name


@dataclass
class InvoiceResult:
    status: str  # "verified", "unverified" or "low_confidence"
    items: Items
    totals: Totals
    tax_summary: list[TaxRow]
    checks: list[CheckResult]
    unconfirmed: list[str]  # figures no passing check confirmed, in words
    unconfirmed_sources: list[Source] = field(default_factory=list)  # matches unconfirmed


class _Record:
    """The checks made, the figures there are, and the ones a check has confirmed."""

    def __init__(self):
        self.checks: list[CheckResult] = []
        self.figures: dict[Source, None] = {}  # an ordered set
        self.confirmed: set[Source] = set()

    def add(self, check: CheckResult, proves: list[Source] | None = None):
        """`proves` is the figures a pass confirms, when not all that were used."""
        self.checks.append(check)
        if check.status is CheckStatus.PASSED:
            self.confirmed.update(check.figures if proves is None else proves)

    def check(self, rule: str, status: CheckStatus, about: Source | None, detail: str,
              used: list[Source | None], proves: list[Source | None] | None = None):
        figures = tuple(source for source in used if source)
        self.add(_about(CheckResult(rule, status, None, None, detail, figures=figures), about),
                 None if proves is None else [source for source in proves if source])


def verify_invoice(tables: list[Table], labels: list[TableLabel]) -> InvoiceResult:
    """Read the items, tax summary and totals, check them and decide the status."""
    record = _Record()
    items = read_items(tables, labels)
    unreadable = [source for t, r, text in items.unreadable
                  for source in _holding(tables, t, r, text)]

    tax_summary: list[TaxRow] = []
    codes = {item.tax_code.casefold() for item in items.items if item.tax_code}
    code_columns: dict[int, int | None] = {}
    for t, (table, label) in enumerate(zip(tables, labels)):
        if label.role == "tax_summary" and table.rows:
            rows, code_columns[t], bad = _read_tax_summary(tables, t, codes)
            tax_summary += rows
            unreadable += bad

    rows, row_sources, bad = _read_totals(tables, labels)
    unreadable += bad
    if not rows:
        rows, row_sources = items.trailing, items.trailing_sources

    for source in dict.fromkeys(unreadable):
        record.figures[source] = None
        record.check("unreadable", CheckStatus.FAILED, source,
                     f"unreadable value {_text(tables, source)!r}", [source])

    taxes = [row for row in tax_summary if row.tax is not None]
    totals, total_checks = find_totals(
        rows, items.items, [row.tax for row in taxes], row_sources,
        [row.sources["tax"] for row in taxes])

    _check_lines(record, items.items, tax_summary, bool(code_columns))
    _check_subtotals(record, items)
    _check_line_numbers(record, items.items)
    insensitive = _hidden_from_gross(items.items)
    for check in total_checks:
        about = None if check.row is None else row_sources[check.row]
        record.add(_about(check, about), [s for s in check.figures if s not in insensitive])
    _check_tax_summary(record, tax_summary, items.items, totals)

    _collect_figures(record, items, tax_summary, rows, row_sources)
    # totals under the items still count when a totals table is read instead of them
    record.figures.update(dict.fromkeys(
        source for (_, value), source in zip(items.trailing, items.trailing_sources)
        if value is not None))
    _collect_unread_figures(record, tables, labels, items, code_columns)
    unconfirmed = sorted((s for s in record.figures if s not in record.confirmed),
                         key=lambda s: (s.table, s.row, s.column))

    status = table_status(record.checks)
    if status is CheckStatus.FAILED:
        verdict = "low_confidence"
    elif status is CheckStatus.UNVERIFIED or unconfirmed or not items.items:
        verdict = "unverified"
    else:
        verdict = "verified"
    return InvoiceResult(
        verdict, items, totals, tax_summary, record.checks,
        [f"table {s.table} row {s.row} column {s.column} (page {s.page}): "
         f"{_text(tables, s)!r}" for s in unconfirmed],
        unconfirmed)


# ---- reading the tax summary and the totals table ----

def _read_tax_summary(tables: list[Table], t: int,
                      codes: set[str]) -> tuple[list[TaxRow], int | None, list[Source]]:
    """The rows of a tax summary, its code column and its unreadable cells. Columns are
    found by what they hold: rates are percentages, and of the two money columns the one
    with the larger figures is the taxable amount."""
    grid = _grid(tables[t])
    width = max(map(len, grid))

    def count(column: int, test) -> int:
        return sum(bool(test(_at(row, column))) for row in grid)

    rate = max(range(width), key=lambda c: count(c, _is_rate))
    if not count(rate, _is_rate):
        return [], None, []
    rated = [r for r, row in enumerate(grid) if _is_rate(_at(row, rate))]
    others = [c for c in range(width) if c != rate]
    code = max(others, key=lambda c: count(c, lambda cell: cell.casefold() in codes), default=None)
    if code is not None and not count(code, lambda cell: cell.casefold() in codes):
        code = next((c for c in others
                     if all(parse_number(_at(grid[r], c)) is None for r in rated)), None)

    def holds_money(column: int) -> bool:
        cells = [_at(grid[r], column) for r in rated]
        return sum(parse_number(cell) is not None or bool(_DAMAGED.fullmatch(cell))
                   for cell in cells) * 2 >= len(cells)

    money = [c for c in others if c != code and holds_money(c)]
    taxable = tax = None
    if len(money) == 2:
        size = {c: sum(abs(parse_number(_at(grid[r], c)) or 0) for r in rated) for c in money}
        taxable, tax = sorted(money, key=size.get, reverse=True)

    rows = []
    for r in rated:
        values, sources = {}, {}
        for name, column, parse in (("taxable", taxable, parse_number), ("rate", rate, _percent),
                                    ("tax", tax, parse_number)):
            values[name] = None if column is None else parse(_at(grid[r], column))
            if values[name] is not None:
                sources[name] = source_of(tables, t, r, column)
        code_text = "" if code is None else _at(grid[r], code)
        if code is not None and code_text:
            sources["code"] = source_of(tables, t, r, code)
        rows.append(TaxRow(code_text, **values, sources=sources))

    unreadable = [
        source_of(tables, t, r, c)
        # the first row is usually headings, and a spanning row has no columns
        for r in range(len(grid)) if (r or r in rated) and not _collapsed(grid[r])
        for c, parse in [(rate, _percent), *((c, parse_number) for c in money)]
        if _has_digit(_at(grid[r], c)) and parse(_at(grid[r], c)) is None]
    return rows, code, unreadable


def _read_totals(tables: list[Table], labels: list[TableLabel]
                 ) -> tuple[list[tuple[str, Decimal | None]], list[Source], list[Source]]:
    """The totals tables as (label, figure) rows, where each figure was read, and the
    unreadable cells. The figure is the last number in the row."""
    rows: list[tuple[str, Decimal | None]] = []
    sources: list[Source] = []
    unreadable: list[Source] = []
    for t, (table, label) in enumerate(zip(tables, labels)):
        if label.role != "totals" or not table.rows:
            continue
        grid = _grid(table)
        width = max(map(len, grid))
        # where a row with no figure should have had one
        usual = max(reversed(range(width)),
                    key=lambda c: sum(parse_number(_at(row, c)) is not None for row in grid))
        for r, cells in enumerate(grid):
            if not any(cells):
                continue
            if _collapsed(cells):
                found = _spanning_total(cells[0])
                if found:
                    name, value = found
                    rows.append((name, value))
                    sources.append(source_of(tables, t, r, 0))
                    if value is None:
                        unreadable.append(sources[-1])
                continue
            figures = [c for c, cell in enumerate(cells) if parse_number(cell) is not None]
            first = next(c for c, cell in enumerate(cells) if cell)  # the label
            damaged = [c for c, cell in enumerate(cells)
                       if c not in figures and not cell.endswith("%")
                       # the label may mention figures; a cell that is only one is not it
                       and (_DAMAGED.fullmatch(cell) if c == first else _DAMAGED.search(cell))]
            unreadable += [source_of(tables, t, r, c) for c in damaged]
            if damaged and (not figures or damaged[-1] > figures[-1]):
                column, value = damaged[-1], None
            elif figures:
                column, value = figures[-1], parse_number(cells[figures[-1]])
            elif r:
                column, value = usual, None
            else:
                continue  # headings
            name = " ".join(dict.fromkeys(
                cell for c, cell in enumerate(cells)
                if cell and c != column and parse_number(cell) is None))
            rows.append((name, value))
            sources.append(source_of(tables, t, r, column))
    return rows, sources, unreadable


def _spanning_total(text: str) -> tuple[str, Decimal | None] | None:
    """A cell across the whole row is a total if it ends in a figure."""
    match = _TRAILING.search(text) or _DAMAGED.search(text)
    if not match:
        return None
    return text[:match.start()].strip(), parse_number(match.group(1))


# ---- the checks ----

def _check_lines(record: _Record, items: list[Item], tax_summary: list[TaxRow], summarised: bool):
    rates: dict[str, set[tuple[Decimal, Source]]] = {}
    for row in tax_summary:
        if row.rate is not None:
            rates.setdefault(row.code.casefold(), set()).add((row.rate, row.sources["rate"]))

    for item in items:
        at = item.sources.get
        qty, price, net = item.qty, item.unit_price, item.net_amount
        # a lump sum has nothing to multiply: the sums it is part of confirm it
        if qty is not None or price is not None:
            used = [at("qty"), at("unit_price"), at("discount_pct"), at("net_amount")]
            if None in (qty, price, net):
                record.check("line_net", CheckStatus.UNVERIFIED, at("net_amount"),
                             "quantity, unit price or net amount is missing", used)
            else:
                kept = 1 - (item.discount_pct or 0) / Decimal(100)
                expected = _money(qty * price * kept)
                # nothing times anything is nothing, which proves nothing about the other
                proves = [at("net_amount"),
                          at("qty") if price * kept else None,
                          at("unit_price") if qty * kept else None,
                          at("discount_pct") if qty * price else None]
                record.check("line_net", _verdict(net, expected, _LINE_TOLERANCE),
                             at("net_amount"), f"stated {net}, computed {expected}", used, proves)

        if not summarised or item.tax_amount is None:
            continue  # no rate is printed anywhere, or no tax on this line
        matching = rates.get((item.tax_code or "").casefold(), set())
        if len({rate for rate, _ in matching}) != 1 or net is None:
            record.check("line_tax", CheckStatus.UNVERIFIED, at("tax_amount"),
                         f"no one tax rate for code {item.tax_code!r}, or no net amount",
                         [at("net_amount"), at("tax_amount")])
            continue
        rate, rate_source = min(matching, key=lambda entry: (entry[1].table, entry[1].row))
        expected = _money(net * rate / 100)
        record.check("line_tax", _verdict(item.tax_amount, expected, _LINE_TOLERANCE),
                     at("tax_amount"), f"stated {item.tax_amount}, computed {expected}",
                     [at("net_amount"), at("tax_amount"), rate_source],
                     [at("tax_amount"), at("net_amount") if rate else None,
                      rate_source if net else None])


def _check_subtotals(record: _Record, items: Items):
    for subtotal in items.subtotals:
        covered = [items.items[i] for i in subtotal.items]
        nets = [item.net_amount for item in covered]
        used = [item.sources.get("net_amount") for item in covered] + [subtotal.stated_source]
        if subtotal.stated is None or not nets or None in nets:
            status = CheckStatus.UNVERIFIED
            detail = "the subtotal or one of its net amounts is missing"
        else:
            status = _verdict(subtotal.stated, sum(nets), _TOLERANCE)
            detail = f"stated {subtotal.stated}, items add up to {sum(nets)}"
        record.check("section_subtotal", status, subtotal.stated_source, detail, used)


def _check_line_numbers(record: _Record, items: list[Item]):
    numbered = [item for item in items if item.line is not None]
    if len(numbered) < 2:
        return
    used = [item.sources.get("line") for item in numbered]
    matches = [_LINE_NUMBER.fullmatch(item.line) for item in numbered]
    if None in matches:
        record.check("line_numbers", CheckStatus.UNVERIFIED, used[matches.index(None)],
                     "line numbers are not all whole numbers", used)
        return
    numbers = [int(match.group(1)) for match in matches]
    gap = next((i for i in range(1, len(numbers)) if numbers[i] != numbers[i - 1] + 1), None)
    if gap is None:
        record.check("line_numbers", CheckStatus.PASSED, used[0],
                     f"lines {numbers[0]} to {numbers[-1]}", used)
    else:
        record.check("line_numbers", CheckStatus.FAILED, used[gap],
                     f"line {numbers[gap]} follows line {numbers[gap - 1]}", used)


def _hidden_from_gross(items: list[Item]) -> set[Source]:
    """Quantities and prices the gross check cannot see: the other of the two is zero."""
    hidden = set()
    for item in items:
        if item.unit_price == 0 and "qty" in item.sources:
            hidden.add(item.sources["qty"])
        if item.qty == 0 and "unit_price" in item.sources:
            hidden.add(item.sources["unit_price"])
    return hidden


def _check_tax_summary(record: _Record, tax_summary: list[TaxRow], items: list[Item],
                       totals: Totals):
    charges = [amount for _, amount in totals.charges]
    sizes = range(len(charges) + 1 if len(charges) <= _MAX_CHARGES else 1)
    uncoded = any(item.tax_code is None for item in items)
    for row in tax_summary:
        at = row.sources.get
        covered = [item for item in items
                   if (item.tax_code or "").casefold() == row.code.casefold() and item.tax_code]
        nets = [item.net_amount for item in covered]
        used = [at("taxable")] + [item.sources.get("net_amount") for item in covered]
        if row.taxable is None or None in nets:
            record.check("tax_taxable", CheckStatus.UNVERIFIED, at("taxable"),
                         "the taxable amount or a net amount is missing", used)
        else:
            # the fewest charges that, with this code's items, make the taxable amount
            chosen = next(
                (subset for size in sizes for subset in combinations(range(len(charges)), size)
                 if _close(row.taxable, sum(nets) + sum(charges[i] for i in subset))), None)
            detail = f"stated {row.taxable}, items of code {row.code!r} add up to {sum(nets)}"
            if chosen is None:
                # what belongs here is not known if no item has this code, if an item's
                # code was not read, or if the totals could not be read far enough to
                # know the charges
                unknown = not covered or uncoded or totals.invoice_total is None
                status = CheckStatus.UNVERIFIED if unknown else CheckStatus.FAILED
            else:
                status = CheckStatus.PASSED
                if totals.charge_sources:
                    used += [totals.charge_sources[i] for i in chosen]
                if chosen:
                    detail += f", charges {sum(charges[i] for i in chosen)}"
            record.check("tax_taxable", status, at("taxable"), detail, used)

        used = [at("taxable"), at("rate"), at("tax")]
        if None in (row.taxable, row.rate, row.tax):
            record.check("tax_rate", CheckStatus.UNVERIFIED, at("tax"),
                         "taxable amount, rate or tax is missing", used)
            continue
        expected = _money(row.taxable * row.rate / 100)
        record.check("tax_rate", _verdict(row.tax, expected, _TOLERANCE), at("tax"),
                     f"stated {row.tax}, computed {expected}", used,
                     [at("tax"), at("taxable") if row.rate else None,
                      at("rate") if row.taxable else None])


# ---- coverage ----

def _collect_figures(record: _Record, items: Items, tax_summary: list[TaxRow],
                     rows: list[tuple[str, Decimal | None]], row_sources: list[Source]):
    """Every figure that was copied out."""
    for item in items.items:
        for name in _ITEM_FIGURES:
            if name in item.sources:
                record.figures[item.sources[name]] = None
    for subtotal in items.subtotals:
        if subtotal.stated is not None:
            record.figures[subtotal.stated_source] = None
    for row in tax_summary:
        for name in ("taxable", "rate", "tax"):
            if name in row.sources:
                record.figures[row.sources[name]] = None
    for (_, value), source in zip(rows, row_sources):
        if value is not None:
            record.figures[source] = None


def _collect_unread_figures(record: _Record, tables: list[Table], labels: list[TableLabel],
                            items: Items, code_columns: dict[int, int | None]):
    """Numbers in the item, totals and tax tables that nothing copied out, such as a second
    amount column. No check can have used them, so they are unconfirmed."""
    item_rows = {item.source for item in items.items}
    texts = {item.sources[name] for item in items.items for name in _ITEM_TEXTS
             if name in item.sources}
    line_columns = {(s.table, s.column) for item in items.items
                    if (s := item.sources.get("line"))}
    taken = set(record.figures)
    for t, (table, label) in enumerate(zip(tables, labels)):
        if label.role not in ("line_items", "totals", "tax_summary"):
            continue
        for r, cells in enumerate(_grid(table)):
            kind = label.rows[r] if r < len(label.rows) else "other"
            if _collapsed(cells):
                # one cell across the row: only the figure at its end can have been read
                source = source_of(tables, t, r, 0)
                unread = len(_AMOUNT.findall(cells[0])) > (source in taken)
                # a tax summary has no use for such a row, so any figure in it is unread
                if unread or (label.role == "tax_summary" and _spanning_total(cells[0])):
                    record.figures[source] = None
                    record.confirmed.discard(source)
                continue
            if label.role == "line_items" and _is_heading(cells, kind):
                continue
            # a figure repeated along a row that is not an item is one spanning cell
            spans = label.role != "tax_summary" and (t, r) not in item_rows
            repeats = set() if not spans else {
                cells[s.column] for s in taken if (s.table, s.row) == (t, r)}
            for c, cell in enumerate(cells):
                if not _is_figure(cell) or cell in repeats or c == code_columns.get(t, -1):
                    continue
                source = source_of(tables, t, r, c)
                if source in taken or source in texts:
                    continue
                if label.role == "line_items":
                    if (t, r) not in item_rows and (t, c) in line_columns:
                        continue
                    # whole numbers in a text column are codes
                    if label.columns.get(c) in _TEXT_COLUMNS and not ("." in cell or "%" in cell):
                        continue
                record.figures[source] = None


# ---- small helpers ----

def _about(check: CheckResult, source: Source | None) -> CheckResult:
    """The check, naming the cell of the figure it is about."""
    if source is None:
        return replace(check, row=None, column=None, table=None)
    return replace(check, row=source.row, column=source.column, table=source.table)


def _holding(tables: list[Table], t: int, r: int, text: str) -> list[Source]:
    """The cells of a row that hold an unreadable text."""
    cells = _grid(tables[t])[r]
    columns = [c for c, cell in enumerate(cells) if cell == text]
    if not columns or _collapsed(cells):
        columns = [next((c for c, cell in enumerate(cells) if text in cell), 0)]
    return [source_of(tables, t, r, c) for c in columns]


def _grid(table: Table) -> list[list[str]]:
    return [[cell.strip() for cell in row] for row in table.rows]


def _text(tables: list[Table], source: Source) -> str:
    return _at(tables[source.table].rows[source.row], source.column).strip()


def _is_rate(text: str) -> bool:
    return text.endswith("%") and _percent(text) is not None


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, ROUND_HALF_UP)


def _close(value: Decimal, expected: Decimal, tolerance: Decimal = _TOLERANCE) -> bool:
    return abs(value - expected) <= tolerance


def _verdict(value: Decimal, expected: Decimal, tolerance: Decimal) -> CheckStatus:
    return CheckStatus.PASSED if _close(value, expected, tolerance) else CheckStatus.FAILED
