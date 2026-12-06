import sqlite3
from contextlib import closing

import pytest

from etl.export_sqlite import EXPORT_TABLES, export_sqlite, sqlite_type
from tests.helpers import q


@pytest.mark.parametrize("mysql_type, expected", [
    ("int", "INTEGER"), ("bigint", "INTEGER"), ("tinyint", "INTEGER"), ("smallint", "INTEGER"),
    ("decimal", "REAL"), ("double", "REAL"), ("varchar", "TEXT"), ("char", "TEXT"), ("enum", "TEXT"),
    ("date", "TEXT"), ("datetime", "TEXT"), ("timestamp", "TEXT"),
])
def test_sqlite_type(mysql_type, expected):
    assert sqlite_type(mysql_type) == expected


@pytest.mark.integration
def test_export_sqlite_row_counts_match(model_view, tmp_path):
    db, schema = tmp_path / "dw.sqlite", tmp_path / "schema.sql"
    counts = export_sqlite(model_view, db, schema_path=schema)
    assert set(counts) == set(EXPORT_TABLES)
    with closing(sqlite3.connect(db)) as lite:
        for table in EXPORT_TABLES:
            mysql_n = q(model_view, f"SELECT COUNT(*) FROM {table}")[0][0]
            lite_n = lite.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            assert counts[table] == mysql_n == lite_n
        names = {r[0] for r in lite.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view') "
                                              "AND name NOT LIKE 'sqlite_%'")}
        assert names == set(EXPORT_TABLES)
        # values survive the type mapping: same aged count and ISO dates
        assert lite.execute("SELECT SUM(high_inventory_age) FROM fact_listing").fetchone()[0] == \
            int(q(model_view, "SELECT SUM(high_inventory_age) FROM fact_listing")[0][0])
        assert lite.execute("SELECT MIN(full_date) FROM dim_date").fetchone()[0] == "2026-01-01"
    ddl = schema.read_text(encoding="utf-8")
    assert all(f"CREATE TABLE {t}" in ddl for t in EXPORT_TABLES)
    assert "REFERENCES dim_vehicle" in ddl and "etl_source_file" not in ddl


@pytest.mark.integration
def test_export_sqlite_overwrites_existing_file(model_view, tmp_path):
    db = tmp_path / "dw.sqlite"
    first = export_sqlite(model_view, db)
    assert export_sqlite(model_view, db) == first
