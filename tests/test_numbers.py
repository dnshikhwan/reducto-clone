from decimal import Decimal

import pytest

from ingest.numbers import parse_number


@pytest.mark.parametrize("text,expected", [
    ("1,234.50", Decimal("1234.50")), ("(1,253)", Decimal("-1253")),
    ("RM 99.00", Decimal("99.00")), ("-45", Decimal("-45")),
    ("-", Decimal("0")), ("–", Decimal("0")),
    ("", None), ("   ", None), ("Total", None), ("1,2a4", None), ("RM'000", None),
])
def test_parse_number(text, expected):
    assert parse_number(text) == expected
