"""Find the totals by where they stand and what they add up to. Their wording is never
read, so a new layout needs no new words."""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from ingest.checks import CheckResult, CheckStatus
from ingest.invoice.items import Item
from ingest.models import Source

_TOLERANCE = Decimal("0.05")  # for sums
_ROUNDING = Decimal("0.05")  # the largest figure taken to be a rounding adjustment
_CENT = Decimal("0.01")


@dataclass
class Totals:
    gross: Decimal | None = None
    discounts: Decimal | None = None
    net_total: Decimal | None = None
    total_tax: Decimal | None = None
    rounding: Decimal | None = None
    invoice_total: Decimal | None = None
    deposit: Decimal | None = None
    balance_due: Decimal | None = None
    charges: list[tuple[str, Decimal]] = field(default_factory=list)  # (printed label, amount)
    # Where each value was copied from, by field name. A deposit added up from several
    # rows has no entry.
    sources: dict[str, Source] = field(default_factory=dict)
    charge_sources: list[Source] = field(default_factory=list)  # matches charges


@dataclass(frozen=True)
class _Row:
    index: int  # position in the rows given
    label: str
    value: Decimal


def find_totals(rows: list[tuple[str, Decimal | None]], items: list[Item],
                tax_amounts: list[Decimal], sources: list[Source] | None = None,
                tax_sources: list[Source] | None = None) -> tuple[Totals, list[CheckResult]]:
    """Read the totals rows, top to bottom. `tax_amounts` is the tax summary's tax column,
    or empty. `sources` says where each row's figure was read, in the same order as `rows`.
    `tax_sources` does the same for `tax_amounts`. The row of a check is a position in
    `rows`, and its `figures` are where the figures it looked at were read."""
    filled = [_Row(i, label, value) for i, (label, value) in enumerate(rows) if value is not None]
    blanks = [i for i, (_, value) in enumerate(rows) if value is None]
    blank_checks = [_check("blank_total", CheckStatus.UNVERIFIED, i, "totals row has no figure",
                           _read_at(sources, [i])) for i in blanks]

    nets = [item.net_amount for item in items]
    anchors = []
    if nets and None not in nets:
        anchors = [p for p, row in enumerate(filled) if _close(row.value, sum(nets))]
    if not anchors:
        missing = _check("net_total", CheckStatus.UNVERIFIED, None,
                         "no totals row equals the sum of the item net amounts",
                         _item_sources(items, "net_amount")
                         + _read_at(sources, [row.index for row in filled]))
        return Totals(), [missing, *blank_checks]

    # The first row equal to the items' sum, unless only a later one lets everything add up:
    # with a discount of zero, the gross above the net total is that same figure.
    taxed = list(tax_sources or []) if tax_amounts else _item_sources(items, "tax_amount")
    readings = [_read(filled, anchor, blanks, items, tax_amounts, sources, taxed)
                for anchor in anchors]
    totals, checks = next(
        (reading for reading in readings
         if all(check.status is CheckStatus.PASSED for check in reading[1])),
        readings[0])
    return totals, checks + blank_checks


def _read(rows: list[_Row], anchor: int, blanks: list[int], items: list[Item],
          tax_amounts: list[Decimal], sources: list[Source] | None,
          taxed: list[Source]) -> tuple[Totals, list[CheckResult]]:
    """The totals, taking `rows[anchor]` as the net total."""
    totals = Totals()
    checks: list[CheckResult] = []
    net = sum(item.net_amount for item in items)

    def keep(name: str, row: _Row):
        setattr(totals, name, row.value)
        if sources:
            totals.sources[name] = sources[row.index]

    def report(rule: str, status: CheckStatus, row: int | None, detail: str,
               used: list[_Row], others: list[Source] = []):
        figures = others + _read_at(sources, [r.index for r in used])
        checks.append(_check(rule, status, row, detail, figures))

    def compare(rule: str, row: int, ok: bool, detail: str, used: list[_Row],
                others: list[Source] = []):
        status = CheckStatus.PASSED if ok else CheckStatus.FAILED
        report(rule, status, row, detail, used, others)

    keep("net_total", rows[anchor])
    report("net_total", CheckStatus.PASSED, rows[anchor].index,
           f"stated {rows[anchor].value}, items add up to {net}",
           [rows[anchor]], _item_sources(items, "net_amount"))

    before = rows[:anchor]
    blank_before = any(i < rows[anchor].index for i in blanks)
    if before or blank_before:
        priced = all(item.qty is not None and item.unit_price is not None for item in items)
        used = [*before, rows[anchor]]
        priced_from = _item_sources(items, "qty", "unit_price")
        if len(before) != 2 or blank_before or not priced:
            report("gross", CheckStatus.UNVERIFIED, before[0].index if before else None,
                   "rows above the net total cannot be read as gross and discounts",
                   used, priced_from)
        else:
            gross, discounts = before
            keep("gross", gross)
            keep("discounts", discounts)
            expected = sum((item.qty * item.unit_price).quantize(_CENT, ROUND_HALF_UP)
                           for item in items)
            compare("gross", gross.index,
                    _close(gross.value, expected) and _close(gross.value + discounts.value, net),
                    f"gross {gross.value}, items before discounts {expected}; "
                    f"less {discounts.value} should give {net}", used, priced_from)

    end = _invoice_total(rows, anchor, net)
    if end is None:
        report("invoice_total", CheckStatus.UNVERIFIED, None,
               "no later row equals the net total plus the rows in between", rows[anchor:])
        return totals, checks
    between = rows[anchor + 1:end]
    _split(between, items, tax_amounts, totals, keep, report, sources, taxed)
    keep("invoice_total", rows[end])
    report("invoice_total", CheckStatus.PASSED, rows[end].index,
           f"stated {rows[end].value}, net total and the rows after it add up to it",
           rows[anchor:end + 1])

    after = rows[end + 1:]
    blank_after = any(i > rows[end].index for i in blanks)
    if blank_after:  # the last readable row may then not be the balance
        report("balance_due", CheckStatus.UNVERIFIED, None,
               "a row below the invoice total has no figure", rows[end:])
    elif after:
        *paid, balance = after
        keep("balance_due", balance)
        if len(paid) == 1:
            keep("deposit", paid[0])
        elif paid:
            totals.deposit = sum(row.value for row in paid)
        expected = rows[end].value + sum(row.value for row in paid)
        added = [row.value for row in paid if row.value > 0]
        if added and _close(balance.value, expected):
            # A deposit reduces the balance, so these rows may not be one: the rows may
            # have been read from the wrong net total.
            report("balance_due", CheckStatus.UNVERIFIED, balance.index,
                   f"{added[0]} is added after the invoice total, not paid off it", rows[end:])
        else:
            compare("balance_due", balance.index, _close(balance.value, expected),
                    f"stated {balance.value}, computed {expected}", rows[end:])
    return totals, checks


def _invoice_total(rows: list[_Row], anchor: int, net: Decimal) -> int | None:
    """The first row equal to the net total plus every row in between, or else the next row
    if it repeats the net total."""
    for end in range(anchor + 2, len(rows)):
        if _close(rows[end].value, net + sum(row.value for row in rows[anchor + 1:end])):
            return end
    if anchor + 1 < len(rows) and _close(rows[anchor + 1].value, net):
        return anchor + 1
    return None


def _split(between: list[_Row], items: list[Item], tax_amounts: list[Decimal], totals: Totals,
           keep, report, sources: list[Source] | None, taxed: list[Source]):
    """Say which rows between net and invoice total are tax, rounding and charges."""
    item_taxes = [item.tax_amount for item in items if item.tax_amount is not None]
    figures = tax_amounts or item_taxes
    tax = rounding = None
    if figures:
        expected = sum(figures)
        # With no tax to find, only a row of exactly nothing is it.
        matches = [row for row in between
                   if _close(row.value, expected) and (expected or not row.value)]
        tax = min(matches, key=lambda row: abs(row.value - expected), default=None)
        if tax is None and expected:
            report("tax_total", CheckStatus.UNVERIFIED, None,
                   f"no totals row equals the tax of {expected}", between, taxed)
    elif len(between) == 1 and abs(between[0].value) > _ROUNDING:
        tax = between[0]  # nothing else says what the tax is

    if tax:
        keep("total_tax", tax)
        report("tax_total", CheckStatus.PASSED, tax.index, f"total tax {tax.value}",
               [tax], taxed)
        candidates = between[between.index(tax) + 1:]
    else:
        candidates = between if len(between) == 1 else []
    rounding = next((row for row in candidates if abs(row.value) <= _ROUNDING), None)
    if rounding:
        keep("rounding", rounding)

    for row in between:
        if row is not tax and row is not rounding:
            totals.charges.append((row.label, row.value))
            if sources:
                totals.charge_sources.append(sources[row.index])


def _close(value: Decimal, expected: Decimal) -> bool:
    return abs(value - expected) <= _TOLERANCE


def _read_at(sources: list[Source] | None, positions: list[int]) -> list[Source]:
    return [sources[i] for i in positions] if sources else []


def _item_sources(items: list[Item], *names: str) -> list[Source]:
    return [item.sources[name] for item in items for name in names if name in item.sources]


def _check(rule: str, status: CheckStatus, row: int | None, detail: str,
           figures: list[Source]) -> CheckResult:
    return CheckResult(rule, status, None, row, detail, figures=tuple(figures))
