"""Value parsing rules for the raw CarGurus CSV fields.

clean/as_int/as_decimal/as_bool/digest are ported from the Phase 2 loader
(CS_DW_DataWarehousing/Phase 2 - Warehouse Design and ETL/load_one_csv.py).
Masked "[PREMIUM]" values and blanks always become None, never 0.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

NULL_TOKENS = {"null", "none", "nan", "n/a", "[premium]"}
DATETIME_FORMATS = ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S")
AGED_THRESHOLD_DAYS = 30
_FLOAT_ID = re.compile(r"(\d+)\.0+")


def clean(value: object) -> str | None:
    """Strip whitespace; blanks and null/masked tokens (any case) become None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.casefold() in NULL_TOKENS:
        return None
    return text


def _number(text: str) -> Decimal | None:
    try:
        number = Decimal(text.replace(",", "").replace("$", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def as_int(value: object) -> int | None:
    """Integer value, or None when blank, masked, non-numeric or not integral ("13.2")."""
    text = clean(value)
    number = None if text is None else _number(text)
    if number is None or number != number.to_integral_value():
        return None
    return int(number)


def as_decimal(value: object, scale: int = 2) -> Decimal | None:
    """Decimal rounded to `scale` places, or None when blank, masked or non-numeric."""
    text = clean(value)
    number = None if text is None else _number(text)
    if number is None:
        return None
    return number.quantize(Decimal("1").scaleb(-scale))


def as_bool(value: object) -> int | None:
    """1 for true/1/yes/y, 0 for false/0/no/n (any case), otherwise None."""
    text = clean(value)
    if text is None:
        return None
    truth = {"true": 1, "1": 1, "yes": 1, "y": 1}
    falsity = {"false": 0, "0": 0, "no": 0, "n": 0}
    return truth.get(text.casefold(), falsity.get(text.casefold()))


def as_id(value: object) -> str | None:
    """Identifier text; an all-digit ID with a float suffix ("362744.0") loses the suffix."""
    text = clean(value)
    if text is None:
        return None
    match = _FLOAT_ID.fullmatch(text)
    return match.group(1) if match else text


def as_datetime(value: object) -> datetime | None:
    """Parse "YYYY-MM-DD HH:MM:SS[.fff]", or None if it matches neither format."""
    text = clean(value)
    if text is None:
        return None
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def digest(values: list[object]) -> str:
    """SHA-256 hex of the values as compact JSON (the Phase 2 profile-hash algorithm)."""
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def high_inventory_age(days_on_market: int | None) -> int | None:
    """Target label: 1 if days on market exceeds 30, 0 otherwise, None when unknown."""
    if days_on_market is None:
        return None
    return 1 if days_on_market > AGED_THRESHOLD_DAYS else 0
