from decimal import Decimal

import pytest

from ingest.numbers import parse_number


@pytest.mark.parametrize("text,expected", [
    ("1,234.50", Decimal("1234.50")), ("(1,253)", Decimal("-1253")),
    ("RM 99.00", Decimal("99.00")), ("-45", Decimal("-45")),
    ("-", Decimal("0")), ("–", Decimal("0")), ("—", Decimal("0")),
    ("RM -", Decimal("0")), ("$ -", Decimal("0")), ("USD –", Decimal("0")),
    ("", None), ("   ", None), ("Total", None), ("1,2a4", None), ("RM'000", None),
])
def test_parse_number(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("$380.00", Decimal("380.00")),
    ("$ 380.00", Decimal("380.00")),
    ("$85.50", Decimal("85.50")),
    ("$584.50", Decimal("584.50")),
    ("$85", Decimal("85")),
    ("$1,234.50", Decimal("1234.50")),
    ("USD 380.00", Decimal("380.00")),
    ("USD380.00", Decimal("380.00")),
    ("usd 380.00", Decimal("380.00")),
    ("US$380.00", Decimal("380.00")),
    ("US$ 380.00", Decimal("380.00")),
    ("SGD 1,200.50", Decimal("1200.50")),
    ("S$85.50", Decimal("85.50")),
    ("S$ 85.50", Decimal("85.50")),
    ("AUD 99.95", Decimal("99.95")),
    ("A$99.95", Decimal("99.95")),
    ("A$ 99.95", Decimal("99.95")),
    ("AU$99.95", Decimal("99.95")),
    ("MYR 1,035.02", Decimal("1035.02")),
    ("MYR1,035.02", Decimal("1035.02")),
    ("RM99.00", Decimal("99.00")),
    ("rm 99.00", Decimal("99.00")),
    ("EUR 250.00", Decimal("250.00")),
    ("€250.00", Decimal("250.00")),
    ("€ 250.00", Decimal("250.00")),
    ("GBP 45.00", Decimal("45.00")),
    ("£45.00", Decimal("45.00")),
    ("£ 45.00", Decimal("45.00")),
    ("JPY 10,000", Decimal("10000")),
    ("CNY 88.00", Decimal("88.00")),
    ("RMB 88.00", Decimal("88.00")),
    ("¥1,000", Decimal("1000")),
    ("¥ 1,000", Decimal("1000")),
    ("￥1,000", Decimal("1000")),
    ("HKD 500.00", Decimal("500.00")),
    ("HK$500.00", Decimal("500.00")),
    ("CAD 75.25", Decimal("75.25")),
    ("C$75.25", Decimal("75.25")),
    ("CA$75.25", Decimal("75.25")),
    ("NZD 60.00", Decimal("60.00")),
    ("NZ$60.00", Decimal("60.00")),
    ("TWD 300", Decimal("300")),
    ("NT$300", Decimal("300")),
    ("CHF 120.00", Decimal("120.00")),
    ("INR 1,500.00", Decimal("1500.00")),
    ("₹1,500.00", Decimal("1500.00")),
    ("Rs. 1,500.00", Decimal("1500.00")),
    ("IDR 50,000", Decimal("50000")),
    ("Rp 50,000", Decimal("50000")),
    ("THB 900.00", Decimal("900.00")),
    ("฿900.00", Decimal("900.00")),
    ("PHP 450.00", Decimal("450.00")),
    ("₱450.00", Decimal("450.00")),
    ("VND 100,000", Decimal("100000")),
    ("₫100,000", Decimal("100000")),
    ("KRW 25,000", Decimal("25000")),
    ("₩25,000", Decimal("25000")),
])
def test_parse_number_with_currency_prefixes(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("-$85.00", Decimal("-85.00")),
    ("- $85.00", Decimal("-85.00")),
    ("-$ 85.00", Decimal("-85.00")),
    ("-$85", Decimal("-85")),
    ("$-85.00", Decimal("-85.00")),
    ("$ -85.00", Decimal("-85.00")),
    ("$-85", Decimal("-85")),
    ("($85.00)", Decimal("-85.00")),
    ("($ 85.00)", Decimal("-85.00")),
    ("($85)", Decimal("-85")),
    ("$(85.00)", Decimal("-85.00")),
    ("$ (85.00)", Decimal("-85.00")),
    ("$(85)", Decimal("-85")),
    ("-RM 85.00", Decimal("-85.00")),
    ("RM -85.00", Decimal("-85.00")),
    ("RM-85.00", Decimal("-85.00")),
    ("(RM 85.00)", Decimal("-85.00")),
    ("RM (85.00)", Decimal("-85.00")),
    ("RM(85.00)", Decimal("-85.00")),
    ("-USD 1,234.50", Decimal("-1234.50")),
    ("USD -1,234.50", Decimal("-1234.50")),
    ("(USD 1,234.50)", Decimal("-1234.50")),
    ("USD (1,234.50)", Decimal("-1234.50")),
    ("-US$85.00", Decimal("-85.00")),
    ("US$-85.00", Decimal("-85.00")),
    ("(US$85.00)", Decimal("-85.00")),
    ("US$(85.00)", Decimal("-85.00")),
    ("-S$85.00", Decimal("-85.00")),
    ("S$-85.00", Decimal("-85.00")),
    ("(S$85.00)", Decimal("-85.00")),
    ("S$(85.00)", Decimal("-85.00")),
    ("-A$85.00", Decimal("-85.00")),
    ("A$-85.00", Decimal("-85.00")),
    ("(A$85.00)", Decimal("-85.00")),
    ("A$(85.00)", Decimal("-85.00")),
    ("-€85.00", Decimal("-85.00")),
    ("€-85.00", Decimal("-85.00")),
    ("(€85.00)", Decimal("-85.00")),
    ("€(85.00)", Decimal("-85.00")),
    ("-£85.00", Decimal("-85.00")),
    ("£-85.00", Decimal("-85.00")),
    ("(£85.00)", Decimal("-85.00")),
    ("£(85.00)", Decimal("-85.00")),
    ("-¥85", Decimal("-85")),
    ("¥-85", Decimal("-85")),
    ("(¥85)", Decimal("-85")),
    ("¥(85)", Decimal("-85")),
])
def test_parse_number_with_negative_currency_forms(text, expected):
    assert parse_number(text) == expected


@pytest.mark.parametrize("text", [
    "$", "USD", "RM", "-$", "($)", "$$85.00", "RM $85.00",
    "--85.00", "-$-85.00", "(-85.00)", "($-85.00)", "$(-85.00)", "-(85.00)",
    "$'000", "USD'000", "85.00 USD", "A-1", "S-1", "Box 5",
])
def test_parse_number_rejects_non_numbers(text):
    assert parse_number(text) is None
