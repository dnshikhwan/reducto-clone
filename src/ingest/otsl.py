"""Read the table format that PaddleOCR-VL returns."""
import re

_CELL = re.compile(r"<(fcel|ecel|lcel|ucel|xcel)>([^<]*)")


def parse_otsl(text: str) -> list[list[str]]:
    """<fcel> carries text; the other cell tags are empty cells; <nl> ends a row."""
    rows = []
    for line in text.split("<nl>"):
        cells = [value.strip() if kind == "fcel" else "" for kind, value in _CELL.findall(line)]
        if cells:
            rows.append(cells)
    return rows
