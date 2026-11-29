"""Copy items and section subtotals out of the item tables. The model's labels are only
suggestions: the figure columns are confirmed by arithmetic."""
import re
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import product

from ingest.invoice.labels import TableLabel
from ingest.models import Source, Table, source_of
from ingest.numbers import CURRENCY, parse_number

_LINE_TOLERANCE = Decimal("0.01")
# quantity x unit price, less the discount, gives the net amount
_FIGURES = ("quantity", "unit_price", "discount_percent", "net_amount")
_NUMERIC = (*_FIGURES, "tax_amount", "line_number")
_QUANTITY = re.compile(r"(.*?\d\)?)\s*([A-Za-z][A-Za-z.]*)?")  # "2", "2 unit", "(1) pcs"
# In a quantity column the unit may also be compound, such as "man-day" or "sq. m", or have
# wrapped inside its cell ("man-d ay"). A space must set it off, and it is kept short, so
# that a misread digit or a sentence after a number is not taken for a unit.
_COMPOUND_UNIT = re.compile(r"(.*?\d\)?)\s+([A-Za-z][A-Za-z./ -]{0,11})")
# A spanning row ending in a figure, and one ending in a figure that was read badly.
_NUM = r"\d[\d,]*(?:\.\d+)?"
_TRAILING = re.compile(
    rf"(?:^|\s)("
    rf"(?:{CURRENCY}\s*)?(?:\(\s*{_NUM}\s*\)|-\s*{_NUM}|{_NUM})"
    rf"|-\s*{CURRENCY}\s*{_NUM}"
    rf"|\(\s*{CURRENCY}\s*{_NUM}\s*\)"
    rf")$",
    re.IGNORECASE,
)
_DAMAGED = re.compile(
    rf"(?:^|\s)((?:(?:-|\()?\s*{CURRENCY}\s*[-(\s]*)?\S*\d\S*\.\S\S\)?)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Item:
    line: str | None
    sku: str | None
    description: str | None
    section: str | None
    uom: str | None
    tax_code: str | None
    qty: Decimal | None
    unit_price: Decimal | None
    discount_pct: Decimal | None
    net_amount: Decimal | None
    tax_amount: Decimal | None
    source: tuple[int, int]  # (table, row)
    sources: dict[str, Source] = field(default_factory=dict)  # by field name


@dataclass(frozen=True)
class Subtotal:
    stated: Decimal | None
    items: list[int]  # positions in Items.items
    source: tuple[int, int]
    stated_source: Source | None = None


@dataclass
class Items:
    items: list[Item] = field(default_factory=list)
    subtotals: list[Subtotal] = field(default_factory=list)
    trailing: list[tuple[str, Decimal | None]] = field(default_factory=list)
    unreadable: list[tuple[int, int, str]] = field(default_factory=list)  # (table, row, text)
    notes: list[str] = field(default_factory=list)
    trailing_sources: list[Source] = field(default_factory=list)  # matches trailing


@dataclass(frozen=True)
class _Figure:
    """A row that is not an item but holds a figure: a subtotal or a total."""
    label: str
    value: Decimal | None
    table: int
    row: int
    column: int
    looks_like_subtotal: bool  # spans the table, or the model calls it a section subtotal


@dataclass
class _Group:
    """Item tables with the same columns, such as one list running over two pages."""
    width: int
    heading: str | None
    tables: list[int]


def read_items(tables: list[Table], labels: list[TableLabel]) -> Items:
    """Read every item table, in order."""
    got = Items()
    found: list[Item | _Figure] = []
    for group in _groups(tables, labels):
        found += _read_group(tables, labels, group, got)
    _place(found, got, tables)
    return got


def _groups(tables: list[Table], labels: list[TableLabel]) -> list[_Group]:
    groups: list[_Group] = []
    for index, (table, label) in enumerate(zip(tables, labels)):
        if label.role != "line_items" or not table.rows:
            continue
        width = max(map(len, table.rows))
        heading = next((_squash(row) for row, kind in zip(table.rows, label.rows)
                        if _is_heading(row, kind)), None)
        last = groups[-1] if groups else None
        if last and last.width == width and (
                heading is None or last.heading is None or heading == last.heading):
            last.tables.append(index)
            last.heading = last.heading or heading
        else:
            groups.append(_Group(width, heading, [index]))
    return groups


def _is_heading(cells: list[str], kind: str) -> bool:
    """The model's `column_header` is not believed for a row that would be lost by it:
    one holding a figure, or one cell spanning the table."""
    return kind == "column_header" and not _collapsed(cells) and not any(map(_is_figure, cells))


def _is_figure(text: str) -> bool:
    """A number, percentage or quantity, or what looks like one read badly."""
    return _has_digit(text) and (
        _quantity(text, compound=False)[0] is not None or _percent(text) is not None
        or bool(_DAMAGED.fullmatch(text.strip())))


def _holds_figures(cells: list[str]) -> bool:
    """Whether at least two different cells are numbers."""
    return len({cell.strip() for cell in cells if _quantity(cell, compound=False)[0] is not None
                or _percent(cell) is not None}) >= 2


def _read_group(tables, labels, group: _Group, got: Items) -> list[Item | _Figure]:
    rows = []  # (table, row, cells, the model's kind)
    for t in group.tables:
        for r, cells in enumerate(tables[t].rows):
            kind = labels[t].rows[r] if r < len(labels[t].rows) else "other"
            if not _is_heading(cells, kind) and _squash(cells) != group.heading:
                rows.append((t, r, [cell.strip() for cell in cells], kind))

    model = labels[max(group.tables, key=lambda t: len(tables[t].rows))].columns
    columns = _confirm_columns(model, [cells for _, _, cells, _ in rows], group.width)
    where = {meaning: c for c, meaning in reversed(list(columns.items()))}
    for t in group.tables:
        _note_changes(got, t, labels[t].columns, where)

    entries = []  # ("title" | "item" | "figure", table, row, cells, kind)
    for t, r, cells, kind in rows:
        if not any(cells):
            continue
        if _collapsed(cells):
            entry = _spanning(got, t, r, cells[0], kind)
        elif _is_item(cells, kind, where):
            entry = ("item", t, r, cells)
        else:
            entry = _other_row(got, t, r, cells, kind, where)
        if entry:
            entries.append(entry)

    item_rows = [entry[3] for entry in entries if entry[0] == "item"]
    if "description" not in where:
        _use_longest_text(columns, where, item_rows, group, got)

    found: list[Item | _Figure] = []
    section: tuple[str, Source] | None = None
    for entry in entries:
        if entry[0] == "title":
            _, t, r, column, text = entry
            section = (text, source_of(tables, t, r, column))
        elif entry[0] == "figure":
            found.append(entry[1])
        else:
            _, t, r, cells = entry
            found.append(_item(tables, t, r, cells, where, section, got))
    return found


def _spanning(got: Items, t: int, r: int, text: str, kind: str):
    """A cell across the whole row is a section title, unless it ends in a figure."""
    match = _TRAILING.search(text)
    damaged = None if match else _DAMAGED.search(text)
    if not (match or damaged):
        return ("title", t, r, 0, text)
    found = (match or damaged).group(1)
    if damaged:
        got.unreadable.append((t, r, found))
    label = text[:(match or damaged).start()].strip()
    return ("figure", _Figure(label, parse_number(found), t, r, 0, True))


def _other_row(got: Items, t: int, r: int, cells: list[str], kind: str, where: dict[str, int]):
    """A row that is not an item: a subtotal or total, a section title, or neither."""
    figures = {c: parse_number(cell) for c, cell in enumerate(cells)
               if c != where.get("line_number") and _has_digit(cell)
               and parse_number(cell) is not None}
    net = where.get("net_amount")
    if net in figures:
        column = net
    elif len(set(figures.values())) == 1:
        column = min(figures)
    else:
        column = None
    # text that should have been a figure
    bad = [cell for c, cell in enumerate(cells)
           if c not in figures and (_DAMAGED.fullmatch(cell) or (c == net and _has_digit(cell)))]
    texts = dict.fromkeys(
        cell for c, cell in enumerate(cells) if cell and c not in figures and cell not in bad)
    label = " ".join(texts)

    if column is None and figures:
        bad += [cells[c] for c in figures]
    got.unreadable += [(t, r, text) for text in dict.fromkeys(bad)]
    if column is None and bad:
        column = net if _at(cells, net) in bad else cells.index(bad[0])
    if column is not None:
        looks = kind == "section_subtotal"
        return ("figure", _Figure(label, figures.get(column), t, r, column, looks))
    if kind == "section_title" and label:
        return ("title", t, r, next(c for c, cell in enumerate(cells) if cell), label)
    return None


def _is_item(cells: list[str], kind: str, where: dict[str, int]) -> bool:
    """A row with figures in the item columns is an item, whatever it was called."""
    quantity = _quantity(_at(cells, where.get("quantity")))[0]
    price = parse_number(_at(cells, where.get("unit_price")))
    net = parse_number(_at(cells, where.get("net_amount")))
    parsed = sum(value is not None for value in (quantity, price, net))
    # Only digits count: a subtotal's title may be repeated across the quantity and price.
    filled = sum(_has_digit(_at(cells, where.get(m)))
                 for m in ("quantity", "unit_price", "net_amount"))
    numbered = _has_digit(_at(cells, where.get("line_number")))
    # With two figures, the third must have been read badly, or the line be numbered:
    # a totals row can hold a total quantity and an amount.
    if parsed == 3 or (parsed == 2 and (filled == 3 or numbered)):
        return True
    return kind == "item" and (filled >= 2 or numbered)


def _item(tables, t: int, r: int, cells: list[str], where: dict[str, int],
          section: tuple[str, Source] | None, got: Items) -> Item:
    values: dict = {}
    sources: dict[str, Source] = {}

    def keep(name: str, meaning: str, value):
        values[name] = value
        if value is not None:
            sources[name] = source_of(tables, t, r, where[meaning])

    def figure(name: str, meaning: str, parse):
        text = _at(cells, where.get(meaning))
        value = parse(text) if text else None
        if text and value is None:
            got.unreadable.append((t, r, text))
        keep(name, meaning, value)

    for name, meaning in (("line", "line_number"), ("sku", "product_code"),
                          ("description", "description"), ("uom", "unit_of_measure"),
                          ("tax_code", "tax_code")):
        keep(name, meaning, _at(cells, where.get(meaning)) or None)
    figure("qty", "quantity", lambda text: _quantity(text)[0])
    figure("unit_price", "unit_price", parse_number)
    figure("discount_pct", "discount_percent", _percent)
    figure("net_amount", "net_amount", parse_number)
    figure("tax_amount", "tax_amount", parse_number)
    unit = _quantity(_at(cells, where.get("quantity")))[1]
    if values["uom"] is None and unit:
        keep("uom", "quantity", unit)
    values["section"] = None
    if section:
        values["section"], sources["section"] = section
    return Item(**values, source=(t, r), sources=sources)


def _place(found: list[Item | _Figure], got: Items, tables: list[Table]):
    """Split the figure rows into section subtotals and the totals under the items."""
    last = max((i for i, entry in enumerate(found) if isinstance(entry, Item)), default=-1)
    since: list[int] = []  # items since the previous subtotal

    def subtotal(row: _Figure):
        source = source_of(tables, row.table, row.row, row.column)
        got.subtotals.append(Subtotal(row.value, list(since), (row.table, row.row), source))
        since.clear()

    for position, entry in enumerate(found):
        if isinstance(entry, Item):
            since.append(len(got.items))
            got.items.append(entry)
        elif position < last:
            subtotal(entry)
        elif (position == last + 1 and last >= 0 and found[last].section
                and (entry.looks_like_subtotal or got.subtotals)):
            subtotal(entry)  # the last section's own subtotal
        else:
            got.trailing.append((entry.label, entry.value))
            got.trailing_sources.append(
                source_of(tables, entry.table, entry.row, entry.column))


def _confirm_columns(model: dict[int, str], rows: list[list[str]], width: int) -> dict[int, str]:
    """The model's columns, with the figure columns replaced if other ones add up and
    its own do not."""
    data = [cells for cells in rows if not _collapsed(cells) and _holds_figures(cells)]
    parsers = {"quantity": lambda text: _quantity(text)[0], "unit_price": parse_number,
               "discount_percent": _percent, "net_amount": parse_number}
    parsed = {name: [[parse(_at(cells, c)) for c in range(width)] for cells in data]
              for name, parse in parsers.items()}

    def holds(choice) -> int:
        quantity, price, discount, net = choice
        count = 0
        for i, cells in enumerate(data):
            q, p = parsed["quantity"][i][quantity], parsed["unit_price"][i][price]
            n = parsed["net_amount"][i][net]
            d = Decimal(0)
            if discount is not None and _at(cells, discount):
                d = parsed["discount_percent"][i][discount]
            if None in (q, p, d, n) or n == 0:  # nothing times nothing proves nothing
                continue
            count += abs(q * p * (1 - d / 100) - n) <= _LINE_TOLERANCE
        return count

    chosen = tuple(next((c for c, m in model.items() if m == name), None) for name in _FIGURES)
    if None not in (chosen[0], chosen[1], chosen[3]) and holds(chosen) * 2 > len(data):
        return dict(model)

    def usable(name: str) -> list[int]:
        """Columns where at least half of the rows hold a value of this kind."""
        return [c for c in range(width)
                if sum(row[c] is not None for row in parsed[name]) * 2 >= len(data)]

    discounts = [None] + [c for c in range(width) if any(_at(cells, c) for cells in data) and all(
        not _at(cells, c) or _percent(_at(cells, c)) is not None for cells in data)]
    best, best_rank = None, (0, 0, False)
    for choice in product(usable("quantity"), usable("unit_price"), discounts,
                          usable("net_amount")):
        used = [c for c in choice if c is not None]
        if len(set(used)) != len(used):
            continue
        # most rows, then closest to the model, then no discount column
        rank = (holds(choice), sum(a == b for a, b in zip(choice, chosen)), choice[2] is None)
        if rank > best_rank:
            best, best_rank = choice, rank
    if best is None or best_rank[0] * 2 <= len(data):
        return dict(model)

    columns = dict(model)
    for name, column in zip(_FIGURES, best):
        old = next((c for c, m in columns.items() if m == name), None)
        displaced = columns.get(column) if column is not None else None
        columns = {c: m for c, m in columns.items() if m != name}
        if column is None:
            continue
        columns[column] = name
        # a swap, so that a column such as the tax amount is not lost
        if old not in (None, column) and displaced:
            columns[old] = displaced
    return dict(sorted(columns.items()))


def _note_changes(got: Items, table: int, model: dict[int, str], where: dict[str, int]):
    for name in _FIGURES:
        labelled = next((c for c, m in model.items() if m == name), None)
        if labelled != where.get(name):
            got.notes.append(f"table {table}: {name} read from {_named(where.get(name))}, "
                             f"labelled as {_named(labelled)}")


def _named(column: int | None) -> str:
    return "no column" if column is None else f"column {column}"


def _use_longest_text(columns: dict[int, str], where: dict[str, int], rows: list[list[str]],
                      group: _Group, got: Items):
    """With no column labelled description, take the longest text. A column labelled
    product_code counts, because the model also gives that label to descriptions."""
    lengths = {}
    for column in range(group.width):
        values = [_at(cells, column) for cells in rows if _at(cells, column)]
        if columns.get(column) not in _NUMERIC and any(parse_number(v) is None for v in values):
            lengths[column] = sum(map(len, values)) / len(values)
    if not lengths:
        return
    chosen = max(lengths, key=lengths.get)
    columns[chosen] = "description"
    where["description"] = chosen
    where.pop("product_code", None)
    codes = [c for c, meaning in columns.items() if meaning == "product_code"]
    if codes:
        where["product_code"] = codes[0]
    got.notes.append(f"table {group.tables[0]}: no column labelled description, "
                     f"using column {chosen}")


def _quantity(text: str, compound: bool = True) -> tuple[Decimal | None, str | None]:
    """The number and unit of a cell. `compound` is off where the cell may be any text."""
    match = _QUANTITY.fullmatch(text.strip())
    if not match and compound:
        match = _COMPOUND_UNIT.fullmatch(text.strip())
    if not match:
        return parse_number(text), None
    return parse_number(match.group(1)), match.group(2)


def _percent(text: str) -> Decimal | None:
    return parse_number(text.strip().removesuffix("%"))


def _at(cells: list[str], column: int | None) -> str:
    return "" if column is None or column >= len(cells) else cells[column]


def _collapsed(cells: list[str]) -> bool:
    """Docling repeats a cell that spans the whole row in every column."""
    return len(cells) > 1 and len(set(cells)) == 1


def _has_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


def _squash(cells: list[str]) -> str:
    """The words of a row, so headings still match when two neighbouring cells were merged."""
    return " ".join(" ".join(cells).split())
