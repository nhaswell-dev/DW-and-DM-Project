"""Text-to-SQL evaluation helpers (pure Python 3.11+, standard library only).

Used in two places:
- locally, by llm/validate_gold.py and tests/test_text2sql_eval.py;
- on the NRP GPU server, by llm/run_nrp.py (copy this file next to run_nrp.py).

Metric: execution accuracy. A predicted query is correct when its result set equals the gold query's
result set: compared as a multiset (row order ignored) unless the question asks for an order, with a
numeric tolerance, and with NULL handled safely. Column names are ignored; column order and count matter.
"""

from __future__ import annotations

import math
import re
import sqlite3
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

DEFAULT_TOL = 1e-6


# ---- result comparison -------------------------------------------------------------------------------------

def _ndigits(tol: float) -> int:
    """Decimal places to round to for a tolerance (1e-6 -> 6, 2e-4 -> 3)."""
    if tol <= 0:
        return 15
    return max(0, int(math.floor(-math.log10(tol) + 1e-9)))


def _normalize_value(value, ndigits: int):
    if value is None:
        return None
    if isinstance(value, (bool, int, float, Decimal)):
        number = round(float(value), ndigits)
        return 0.0 if number == 0 else number          # folds -0.0 into 0.0
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def normalize_rows(rows, tol: float = DEFAULT_TOL) -> list[tuple]:
    """Rows -> list of tuples: numbers as floats rounded to the tolerance, dates as ISO text, NULL kept as None."""
    ndigits = _ndigits(tol)
    return [tuple(_normalize_value(v, ndigits) for v in row) for row in rows]


def _cell_key(value):
    """Sort key that never compares across types: NULL < numbers < text."""
    if value is None:
        return (0, 0.0, "")
    if isinstance(value, float):
        return (1, value, "")
    return (2, 0.0, value)


def _cells_equal(a, b, tol: float) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=tol, abs_tol=tol)
    if isinstance(a, float) or isinstance(b, float):
        return False
    return a == b


def _rows_equal(a: tuple, b: tuple, tol: float) -> bool:
    return len(a) == len(b) and all(_cells_equal(x, y, tol) for x, y in zip(a, b))


def results_match(pred_rows, gold_rows, ordered: bool, tol: float = DEFAULT_TOL) -> bool:
    """True when two result sets are equal (multiset unless ordered), within a numeric tolerance."""
    if pred_rows is None or gold_rows is None:
        return False
    pred, gold = normalize_rows(pred_rows, tol), normalize_rows(gold_rows, tol)
    if len(pred) != len(gold):
        return False
    if not ordered:
        def row_key(row):
            return tuple(_cell_key(v) for v in row)
        pred, gold = sorted(pred, key=row_key), sorted(gold, key=row_key)
    return all(_rows_equal(p, g, tol) for p, g in zip(pred, gold))


# ---- SQL extraction ----------------------------------------------------------------------------------------

_FENCE = re.compile(r"```[ \t]*(?:sql|sqlite|mysql)?[ \t]*\n?(.*?)(?:```|\Z)", re.IGNORECASE | re.DOTALL)
_START = re.compile(r"\b(SELECT|WITH)\b", re.IGNORECASE)


def _first_statement(sql: str) -> str:
    """Text up to the first ';' that is outside quotes."""
    quote = None
    for i, ch in enumerate(sql):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"', "`"):
            quote = ch
        elif ch == ";":
            return sql[:i]
    return sql


def extract_sql(model_text) -> str:
    """Pull one SQL statement out of a model reply: the first ``` fenced block, else from the first SELECT/WITH."""
    if not model_text:
        return ""
    text = str(model_text)
    match = _FENCE.search(text) if "```" in text else None
    candidate = match.group(1) if match else text
    start = _START.search(candidate)
    if not start:
        return ""
    return _first_statement(candidate[start.start():]).strip()


# ---- execution ---------------------------------------------------------------------------------------------

def execute(db_path, sql: str, timeout_s: float = 30.0, max_rows: int = 10000):
    """Run one statement on a SQLite file opened read-only. Returns (rows, None) or (None, error message)."""
    if not sql or not sql.strip():
        return None, "empty SQL"
    path = Path(db_path)
    if not path.exists():
        return None, f"database not found: {path}"
    deadline = time.monotonic() + timeout_s
    timed_out = {"flag": False}

    def progress():
        if time.monotonic() > deadline:
            timed_out["flag"] = True
            return 1
        return 0

    conn = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        conn.execute("PRAGMA query_only = ON")
        conn.set_progress_handler(progress, 10000)
        cursor = conn.execute(sql)
        rows = cursor.fetchmany(max_rows + 1)
        if len(rows) > max_rows:
            return None, f"too many rows (more than {max_rows})"
        return [tuple(r) for r in rows], None
    except Exception as exc:  # noqa: BLE001 - any failure is a scored error, never a crash
        if timed_out["flag"]:
            return None, f"timeout after {timeout_s:g}s"
        return None, f"{type(exc).__name__}: {exc}"
    finally:
        if conn is not None:
            conn.close()


# ---- scoring -----------------------------------------------------------------------------------------------

def _rates(items: list[dict]) -> dict:
    n = len(items)
    if n == 0:
        return {"n": 0, "execution_accuracy": 0.0, "valid_sql_rate": 0.0}
    return {"n": n,
            "execution_accuracy": sum(1 for r in items if r.get("matched")) / n,
            "valid_sql_rate": sum(1 for r in items if not r.get("error")) / n}


def score(results: list[dict]) -> dict:
    """Execution accuracy and valid-SQL rate, overall and per difficulty.

    Each result needs 'difficulty', 'matched' (bool) and 'error' (None when the SQL ran).
    """
    by_difficulty: dict[str, list[dict]] = {}
    for r in results:
        by_difficulty.setdefault(r.get("difficulty", "unknown"), []).append(r)
    return {**_rates(results), "by_difficulty": {d: _rates(items) for d, items in by_difficulty.items()}}
