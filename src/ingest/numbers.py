"""Parse the number formats found in invoices and financial statements."""
import re
from decimal import Decimal

_CODES = (
    r"USD|SGD|AUD|MYR|EUR|GBP|JPY|CNY|RMB|HKD|TWD|CAD|NZD|CHF|INR|IDR|THB|PHP|VND|KRW|"
    r"BND|AED|SAR|QAR|KWD|BHD|OMR|ZAR|BRL|MXN|SEK|NOK|DKK|PLN|CZK|HUF|RUB|PKR|BDT|LKR|"
    r"NPR|MMK|KHR|LAK|RM|Rp\.?|Rs\.?|S?Fr\.?|kr\.?"
)
_SYMBOLS = r"[$€£¥￥₹₩₱₫฿₴₦₲₵₡₸₺₼₾₿¢]"
CURRENCY = rf"(?:(?:[A-Z]{{1,3}})?{_SYMBOLS}|(?:{_CODES})(?![A-Za-z]))"
_CURRENCY_PREFIX = re.compile(rf"^{CURRENCY}\s*", re.IGNORECASE)
_UNSIGNED = re.compile(r"(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
_NIL = {"-", "–", "—"}


def parse_number(text: str) -> Decimal | None:
    """Return the value, or None if the text is empty or not a number."""
    value = text.strip()
    if value in _NIL:
        return Decimal("0")
    negative = False
    if value.startswith("(") and value.endswith(")"):
        negative = True
        value = _CURRENCY_PREFIX.sub("", value[1:-1].strip(), count=1)
    elif value.startswith("-"):
        negative = True
        value = _CURRENCY_PREFIX.sub("", value[1:].strip(), count=1)
    else:
        value = _CURRENCY_PREFIX.sub("", value, count=1)
        if value in _NIL:
            return Decimal("0")
        if value.startswith("(") and value.endswith(")"):
            negative = True
            value = value[1:-1].strip()
        elif value.startswith("-"):
            negative = True
            value = value[1:].strip()
    if not _UNSIGNED.fullmatch(value):
        return None
    number = Decimal(value.replace(",", ""))
    return -number if negative else number


def mark_before(figure: str, printed: str) -> str | None:
    """The currency mark that `printed` shows just before `figure`, a figure as stored."""
    digits = figure.strip(" -()").replace(",", "")
    if not digits[:1].isdigit():
        return None
    match = re.search(
        rf"({CURRENCY})\s*[-(]?\s*{re.escape(digits)}(?!\.?\d)",
        printed.replace(",", ""),
        re.IGNORECASE,
    )
    return match.group(1) if match else None
