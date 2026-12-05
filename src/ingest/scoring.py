"""Score parsed tables and extracted invoice fields against known answers."""
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from ingest.numbers import parse_number

Rows = list[list[str]]


@dataclass(frozen=True)
class TableScore:
    cells: int
    cells_ok: int
    nums: int
    nums_found: int


@dataclass(frozen=True)
class FieldMatch:
    field: str
    expected: str | None
    predicted: str | None
    matched: bool
    has_box: bool


@dataclass(frozen=True)
class FieldScore:
    expected: int
    predicted: int
    correct: int
    with_box: int
    matches: list[FieldMatch]


@dataclass(frozen=True)
class LineItemScore:
    expected_items: int
    predicted_items: int
    exact_items: int
    expected_nums: int
    matched_nums: int


_LINE_NUM_FIELDS = ("qty", "unit_price", "net_amount")
_LEADING_QTY = re.compile(r"^\s*([(-]?\d[\d,]*(?:\.\d+)?\)?)")


def _parse_item_num(field: str, value) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    parsed = parse_number(text)
    if parsed is not None:
        return parsed
    if field == "qty":
        if match := _LEADING_QTY.match(text):
            return parse_number(match.group(1))
    return None


def score_line_items(truth_items: list[dict], form: dict) -> LineItemScore:
    """Compare extracted line-item numeric tuples (qty, unit_price, net_amount) against truth."""
    pred_items = form.get("line_items") if isinstance(form.get("line_items"), list) else []
    unused = [
        {k: _parse_item_num(k, item.get(k)) for k in _LINE_NUM_FIELDS}
        for item in pred_items
        if isinstance(item, dict)
    ]
    expected_nums = 0
    matched_nums = 0
    exact_items = 0
    for truth in truth_items:
        exp = {k: _parse_item_num(k, truth.get(k)) for k in _LINE_NUM_FIELDS}
        present = [k for k in _LINE_NUM_FIELDS if exp[k] is not None]
        expected_nums += len(present)
        if not unused:
            continue

        def _matches(pred: dict[str, Decimal | None]) -> int:
            return sum(pred[k] is not None and pred[k] == exp[k] for k in present)

        best_idx = max(range(len(unused)), key=lambda i: _matches(unused[i]))
        hits = _matches(unused[best_idx])
        if hits > 0:
            unused.pop(best_idx)
            matched_nums += hits
            if hits == len(present):
                exact_items += 1
    return LineItemScore(
        expected_items=len(truth_items),
        predicted_items=len(pred_items),
        exact_items=exact_items,
        expected_nums=expected_nums,
        matched_nums=matched_nums,
    )


def _normal(text: str) -> str:
    return re.sub(r"[\s,]+", "", text).lower()


def _normal_phrase(text: str) -> str:
    return " ".join(text.split()).casefold()


def _form_value(form: dict, field_id: str) -> str | None:
    if "." not in field_id:
        return None
    section, key = field_id.split(".", 1)
    part = form.get(section)
    if not isinstance(part, dict):
        return None
    value = part.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _field_matches(field_id: str, expected: str, predicted: str) -> bool:
    if field_id.startswith("totals."):
        exp_num = parse_number(expected)
        pred_num = parse_number(predicted)
        if exp_num is not None and pred_num is not None:
            return exp_num == pred_num
    return _normal_phrase(expected) == _normal_phrase(predicted)


def score_fields(
    truth_fields: dict[str, str | None],
    form: dict,
    boxed_ids: set[str] | None = None,
) -> FieldScore:
    """Compare extracted invoice form fields against known ground truth."""
    boxed = boxed_ids or set()
    matches: list[FieldMatch] = []
    expected_count = predicted_count = correct_count = with_box_count = 0
    for field_id, raw_expected in truth_fields.items():
        expected = raw_expected.strip() if isinstance(raw_expected, str) and raw_expected.strip() else None
        predicted = _form_value(form, field_id)
        has_box = bool(predicted and field_id in boxed)
        if expected is not None:
            expected_count += 1
            if predicted is not None:
                predicted_count += 1
                matched = _field_matches(field_id, expected, predicted)
                if matched:
                    correct_count += 1
                    if has_box:
                        with_box_count += 1
            else:
                matched = False
        else:
            if predicted is not None:
                predicted_count += 1
                matched = False
            else:
                matched = True
        matches.append(FieldMatch(field_id, expected, predicted, matched, has_box))
    return FieldScore(expected_count, predicted_count, correct_count, with_box_count, matches)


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
