from datetime import datetime
from decimal import Decimal

import pytest

from etl.parsing import as_bool, as_datetime, as_decimal, as_id, as_int, digest, high_inventory_age


@pytest.mark.parametrize("raw,expected", [("2016", 2016), ("25413.0", 25413), ("13.2", None),
    ("1,234", 1234), ("$5", 5), ("-3030", -3030), ("[PREMIUM]", None), ("[premium]", None), ("", None), (None, None)])
def test_as_int(raw, expected):
    assert as_int(raw) == expected


@pytest.mark.parametrize("raw", ["inf", "-Infinity", "sNaN"])
def test_non_finite_numbers_become_none(raw):
    assert as_int(raw) is None and as_decimal(raw) is None


def test_as_decimal():
    assert as_decimal("-1133") == Decimal("-1133.00")
    assert as_decimal("4.75") == Decimal("4.75")
    assert as_decimal("abc") is None


@pytest.mark.parametrize("raw,expected", [("true", 1), ("TRUE", 1), ("False", 0), ("0", 0), ("", None), ("maybe", None)])
def test_as_bool(raw, expected):
    assert as_bool(raw) == expected


@pytest.mark.parametrize("raw,expected", [("362744", "362744"), ("362744.0", "362744"), (" 362744 ", "362744"),
    ("t115495", "t115495"), ("", None)])
def test_as_id(raw, expected):
    assert as_id(raw) == expected


def test_as_datetime():
    assert as_datetime("2026-08-12 21:31:13.677") == datetime(2026, 8, 12, 21, 31, 13, 677000)
    assert as_datetime("2026-08-12 21:31:13") == datetime(2026, 8, 12, 21, 31, 13)
    assert as_datetime("yesterday") is None


@pytest.mark.parametrize("dom,expected", [(None, None), (0, 0), (30, 0), (31, 1)])
def test_high_inventory_age(dom, expected):
    assert high_inventory_age(dom) == expected


def test_digest_is_stable():
    assert digest(["a", None, 1]) == digest(["a", None, 1]) != digest(["a", None, 2])
