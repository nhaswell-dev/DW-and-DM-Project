import sqlite3
from datetime import date, datetime
from decimal import Decimal

import pytest

from llm.text2sql_eval import execute, extract_sql, normalize_rows, results_match, score


# ---- normalize_rows ----------------------------------------------------------------------------------------

def test_normalize_rows_numbers_become_rounded_floats():
    rows = normalize_rows([(1, Decimal("2.50"), 3.0000000001, True)])
    assert rows == [(1.0, 2.5, 3.0, 1.0)]
    assert all(isinstance(v, float) for v in rows[0])


def test_normalize_rows_keeps_none_and_strings_and_isoformats_dates():
    rows = normalize_rows([(None, "Ford", date(2026, 8, 11), datetime(2026, 8, 11, 10, 0, 0))])
    assert rows == [(None, "Ford", "2026-08-11", "2026-08-11 10:00:00")]


def test_normalize_rows_negative_zero_and_bytes():
    assert normalize_rows([(-0.0, b"abc")]) == [(0.0, "abc")]


def test_normalize_rows_accepts_lists_and_returns_tuples():
    assert normalize_rows([[1, "a"]]) == [(1.0, "a")]


# ---- results_match -----------------------------------------------------------------------------------------

def test_results_match_order_insensitive_by_default():
    assert results_match([("a", 1), ("b", 2)], [("b", 2), ("a", 1)], ordered=False)


def test_results_match_ordered_requires_same_order():
    assert results_match([("a", 1), ("b", 2)], [("a", 1), ("b", 2)], ordered=True)
    assert not results_match([("a", 1), ("b", 2)], [("b", 2), ("a", 1)], ordered=True)


def test_results_match_is_a_multiset_compare():
    assert not results_match([("a",), ("a",)], [("a",)], ordered=False)
    assert not results_match([("a",), ("b",)], [("a",), ("a",)], ordered=False)


def test_results_match_numeric_tolerance_and_types():
    assert results_match([(0.1 + 0.2,)], [(Decimal("0.3"),)], ordered=False)
    assert results_match([(5,)], [(5.0,)], ordered=True)
    assert results_match([(1.0000004,)], [(1.0,)], ordered=False)
    assert not results_match([(1.001,)], [(1.0,)], ordered=False)
    assert results_match([(0.0856,)], [(0.085578,)], ordered=False, tol=2e-4)


def test_results_match_none_safe():
    assert results_match([(None, "x"), (1, "y")], [(1, "y"), (None, "x")], ordered=False)
    assert not results_match([(None,)], [(0,)], ordered=False)
    assert not results_match(None, [(1,)], ordered=False)


def test_results_match_shape_mismatch():
    assert not results_match([("a", 1)], [("a",)], ordered=False)
    assert not results_match([], [("a",)], ordered=False)
    assert results_match([], [], ordered=True)


def test_results_match_mixed_types_in_a_column_do_not_crash():
    assert not results_match([("a",), (1,)], [(1,), (None,)], ordered=False)
    assert results_match([("a",), (1,), (None,)], [(None,), (1,), ("a",)], ordered=False)


def test_results_match_string_vs_number_is_not_equal():
    assert not results_match([("1",)], [(1,)], ordered=False)


# ---- extract_sql -------------------------------------------------------------------------------------------

def test_extract_sql_from_sql_fence():
    text = "Here is the query:\n```sql\nSELECT COUNT(*)\nFROM fact_listing;\n```\nIt counts rows."
    assert extract_sql(text) == "SELECT COUNT(*)\nFROM fact_listing"


def test_extract_sql_from_plain_fence_and_first_block_only():
    text = "```\nSELECT 1\n```\nor\n```sql\nSELECT 2\n```"
    assert extract_sql(text) == "SELECT 1"


def test_extract_sql_unclosed_fence():
    assert extract_sql("```sql\nSELECT make FROM dim_vehicle") == "SELECT make FROM dim_vehicle"


def test_extract_sql_plain_text_with_preamble():
    text = "Sure. SELECT AVG(days_on_market) FROM fact_listing; This works."
    assert extract_sql(text) == "SELECT AVG(days_on_market) FROM fact_listing"


def test_extract_sql_with_cte_and_lowercase():
    assert extract_sql("with t as (select 1 as x) select x from t") == "with t as (select 1 as x) select x from t"


def test_extract_sql_nothing_found():
    assert extract_sql("I cannot answer that.") == ""
    assert extract_sql("") == ""
    assert extract_sql(None) == ""


def test_extract_sql_keeps_semicolons_inside_strings():
    assert extract_sql("SELECT 'a;b' AS s; SELECT 2") == "SELECT 'a;b' AS s"


# ---- execute -----------------------------------------------------------------------------------------------

@pytest.fixture
def tiny_db(tmp_path):
    path = tmp_path / "tiny.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT, v REAL)")
        conn.executemany("INSERT INTO t VALUES (?, ?, ?)", [(1, "a", 1.5), (2, "b", None), (3, "c", 2.5)])
    conn.close()
    return path


def test_execute_returns_rows(tiny_db):
    rows, error = execute(tiny_db, "SELECT name, v FROM t ORDER BY id")
    assert error is None and rows == [("a", 1.5), ("b", None), ("c", 2.5)]


def test_execute_reports_syntax_errors(tiny_db):
    rows, error = execute(tiny_db, "SELEC name FROM t")
    assert rows is None and "syntax" in error


def test_execute_is_read_only(tiny_db):
    rows, error = execute(tiny_db, "DELETE FROM t")
    assert rows is None and error
    assert execute(tiny_db, "SELECT COUNT(*) FROM t") == ([(3,)], None)


def test_execute_empty_sql(tiny_db):
    assert execute(tiny_db, "  ") == (None, "empty SQL")


def test_execute_missing_db(tmp_path):
    rows, error = execute(tmp_path / "nope.sqlite", "SELECT 1")
    assert rows is None and error


def test_execute_times_out_runaway_queries(tiny_db):
    runaway = ("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
               "SELECT COUNT(*) FROM n")
    rows, error = execute(tiny_db, runaway, timeout_s=0.5)
    assert rows is None and "timeout" in error


def test_execute_caps_huge_results(tiny_db):
    rows, error = execute(tiny_db, "SELECT a.id FROM t a, t b", max_rows=5)
    assert rows is None and "too many rows" in error


# ---- score -------------------------------------------------------------------------------------------------

def test_score_overall_and_by_difficulty():
    results = [
        {"difficulty": "single_table", "matched": True, "error": None},
        {"difficulty": "single_table", "matched": False, "error": None},
        {"difficulty": "one_join", "matched": False, "error": "no such column: x"},
        {"difficulty": "one_join", "matched": True, "error": None},
    ]
    s = score(results)
    assert s["n"] == 4
    assert s["execution_accuracy"] == pytest.approx(0.5)
    assert s["valid_sql_rate"] == pytest.approx(0.75)
    assert s["by_difficulty"]["single_table"] == {"n": 2, "execution_accuracy": 0.5, "valid_sql_rate": 1.0}
    assert s["by_difficulty"]["one_join"] == {"n": 2, "execution_accuracy": 0.5, "valid_sql_rate": 0.5}


def test_score_empty():
    assert score([]) == {"n": 0, "execution_accuracy": 0.0, "valid_sql_rate": 0.0, "by_difficulty": {}}
