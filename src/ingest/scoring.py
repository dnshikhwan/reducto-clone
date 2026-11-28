"""Score parsed tables against known answers."""
import re
from collections import Counter
from dataclasses import dataclass

from ingest.numbers import parse_number

Rows = list[list[str]]


@dataclass(frozen=True)
class TableScore:
    cells: int
    cells_ok: int
    nums: int
    nums_found: int


def _normal(text: str) -> str:
    return re.sub(r"[\s,]+", "", text).lower()


def _correct_cells(truth: Rows, predicted: Rows) -> int:
    return sum(
        r < len(predicted) and c < len(predicted[r]) and _normal(predicted[r][c]) == _normal(value)
        for r, row in enumerate(truth) for c, value in enumerate(row) if value.strip())


def score_tables(truth: list[Rows], predicted: list[Rows]) -> TableScore:
    """Pair each truth table with the unused predicted table that matches it best."""
    unused = list(predicted)
    cells = cells_ok = nums = nums_found = 0
    for table in truth:
        values = [value for row in table for value in row if value.strip()]
        numbers = Counter(_normal(v) for v in values if parse_number(v) is not None)
        cells += len(values)
        nums += numbers.total()
        if not unused:
            continue
        best = max(range(len(unused)), key=lambda i: _correct_cells(table, unused[i]))
        match = unused.pop(best)
        cells_ok += _correct_cells(table, match)
        nums_found += (numbers & Counter(_normal(v) for row in match for v in row)).total()
    return TableScore(cells, cells_ok, nums, nums_found)
