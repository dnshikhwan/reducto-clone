"""Parse the number formats found in invoices and financial statements."""
import re
from decimal import Decimal

_NUMBER = re.compile(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
_NIL = {"-", "–", "—"}


def parse_number(text: str) -> Decimal | None:
    """Return the value, or None if the text is empty or not a number."""
    value = re.sub(r"^RM\s*", "", text.strip(), flags=re.IGNORECASE)
    if value in _NIL:
        return Decimal("0")
    negative = value.startswith("(") and value.endswith(")")
    if negative:
        value = value[1:-1].strip()
    if not _NUMBER.fullmatch(value):
        return None
    number = Decimal(value.replace(",", ""))
    return -number if negative else number
