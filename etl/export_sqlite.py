"""Copy the star-schema tables from MySQL into a SQLite file for the text-to-SQL experiment (spec section 10).

- Tables only (no views, no etl_source_file): fact_listing, dim_date, dim_vehicle, dim_dealer, dim_location.
- Types: integers -> INTEGER, DECIMAL/DOUBLE -> REAL, text/ENUM -> TEXT, DATE/DATETIME -> ISO-8601 TEXT.
- Primary keys and the foreign keys between exported tables are kept, so the DDL shows the joins.
- A few short column comments are written into the DDL; llm/schema.sql is that DDL, read back from SQLite,
  and is the schema shown to the model.

    python -m etl.export_sqlite --out data/cargurus_dw.sqlite            # also writes llm/schema.sql
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from etl.db import REPO_ROOT

EXPORT_TABLES = ("dim_date", "dim_vehicle", "dim_dealer", "dim_location", "fact_listing")
FACT_INDEXES = ("first_seen_date_key", "vehicle_key", "dealer_key", "location_key")
DEFAULT_OUT = REPO_ROOT / "data" / "cargurus_dw.sqlite"
DEFAULT_SCHEMA = REPO_ROOT / "llm" / "schema.sql"

COLUMN_NOTES = {
    ("fact_listing", "listing_key"): "one row per used-vehicle listing (first-seen cohort)",
    ("fact_listing", "first_seen_date_key"): "date the listing was first seen (dim_date.date_key, YYYYMMDD)",
    ("fact_listing", "days_on_market"): "days the listing has been on the market",
    ("fact_listing", "deal_rating_key"): "CarGurus deal rating, e.g. GREAT_PRICE, GOOD_PRICE, FAIR_PRICE",
    ("fact_listing", "high_inventory_age"): "1 = aged listing (days_on_market > 30), 0 = not aged",
    ("dim_dealer", "dealer_key"): "one row per dealer profile version; count dealers with DISTINCT seller_id",
    ("dim_dealer", "is_franchise_dealer"): "1 = franchise dealer, NULL = not flagged",
    ("dim_location", "census_region"): "US Census region: Northeast, Midwest, South, West",
    ("dim_location", "seller_state"): "two-letter US state code, e.g. GA",
    ("dim_vehicle", "vehicle_condition"): "USED or CPO (certified pre-owned)",
}

_INTEGER = {"tinyint", "smallint", "mediumint", "int", "integer", "bigint", "bit", "year"}
_REAL = {"decimal", "numeric", "float", "double", "real"}


def sqlite_type(mysql_data_type: str) -> str:
    """SQLite column type for a MySQL information_schema DATA_TYPE."""
    t = mysql_data_type.lower()
    if t in _INTEGER:
        return "INTEGER"
    if t in _REAL:
        return "REAL"
    return "TEXT"


def _rows(conn, sql: str, params: tuple = ()) -> list[tuple]:
    with closing(conn.cursor()) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def table_ddl(conn, table: str) -> tuple[str, list[str]]:
    """CREATE TABLE text for SQLite, and the column names in order."""
    columns = _rows(conn, "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                          "WHERE table_schema = DATABASE() AND table_name = %s ORDER BY ordinal_position", (table,))
    pk = [r[0] for r in _rows(conn, "SELECT column_name FROM information_schema.key_column_usage "
                                    "WHERE table_schema = DATABASE() AND table_name = %s "
                                    "AND constraint_name = 'PRIMARY' ORDER BY ordinal_position", (table,))]
    fks = _rows(conn, "SELECT column_name, referenced_table_name, referenced_column_name "
                      "FROM information_schema.key_column_usage WHERE table_schema = DATABASE() "
                      "AND table_name = %s AND referenced_table_name IS NOT NULL "
                      "ORDER BY ordinal_position", (table,))
    lines = []
    for name, data_type, nullable in columns:
        line = f"  {name} {sqlite_type(data_type)}"
        if pk == [name]:
            line += " PRIMARY KEY"
        elif nullable == "NO":
            line += " NOT NULL"
        lines.append([line, COLUMN_NOTES.get((table, name))])
    if len(pk) > 1:
        lines.append([f"  PRIMARY KEY ({', '.join(pk)})", None])
    for column, ref_table, ref_column in fks:
        if ref_table in EXPORT_TABLES:
            lines.append([f"  FOREIGN KEY ({column}) REFERENCES {ref_table}({ref_column})", None])
    body = []
    for i, (line, note) in enumerate(lines):
        text = line + ("," if i < len(lines) - 1 else "")
        body.append(f"{text}  -- {note}" if note else text)
    return f"CREATE TABLE {table} (\n" + "\n".join(body) + "\n)", [c[0] for c in columns]


def _lite_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="milliseconds" if value.microsecond else "seconds")
    if isinstance(value, date):
        return value.isoformat()
    return value


def export_sqlite(conn, path: Path, schema_path: Path | None = None, batch_size: int = 5000) -> dict[str, int]:
    """Copy EXPORT_TABLES into a new SQLite file at path (replacing it); return the row count per table."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    counts = {}
    with closing(sqlite3.connect(tmp)) as lite:
        for table in EXPORT_TABLES:
            ddl, columns = table_ddl(conn, table)
            lite.execute(ddl)
            insert = f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns))})"
            n = 0
            with closing(conn.cursor()) as cursor:
                cursor.execute(f"SELECT {', '.join(columns)} FROM {table}")
                while batch := cursor.fetchmany(batch_size):
                    lite.executemany(insert, ([_lite_value(v) for v in row] for row in batch))
                    n += len(batch)
            counts[table] = n
        for column in FACT_INDEXES:
            lite.execute(f"CREATE INDEX ix_fact_{column} ON fact_listing ({column})")
        lite.commit()
        lite.execute("ANALYZE")
        ddl_text = [r[0] for r in lite.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")]
    conn.commit()   # close the read-only MySQL transaction
    os.replace(tmp, path)
    if schema_path is not None:
        write_schema(ddl_text, Path(schema_path))
    return counts


def write_schema(ddl: list[str], schema_path: Path) -> Path:
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    header = ("-- SQLite schema of cargurus_dw.sqlite (CarGurus used-vehicle listings star schema).\n"
              "-- Generated by etl/export_sqlite.py; do not edit by hand.\n\n")
    schema_path.write_text(header + ";\n\n".join(ddl) + ";\n", encoding="utf-8")
    return schema_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="SQLite file to write")
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA, help="DDL file to write (prompt schema)")
    parser.add_argument("--database", default=None, help="MySQL database (default: $MYSQL_DATABASE or cargurus_dw)")
    args = parser.parse_args(argv)
    from etl.db import connect

    with closing(connect(args.database)) as conn:
        counts = export_sqlite(conn, args.out, schema_path=args.schema)
    for table, n in counts.items():
        print(f"{table}: {n} rows")
    print(f"wrote {args.out} ({args.out.stat().st_size / 1e6:.1f} MB) and {args.schema}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
