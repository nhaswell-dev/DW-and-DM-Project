"""Reconcile the warehouse against data/raw/MANIFEST.csv and write a markdown report.

Blocking checks prove every manifest file landed completely and the star schema
is referentially sound; non-blocking checks are reported for the write-up.
`--rebuild` drops and recreates the database from the raw files first.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from etl.batch import manifest_problems, read_manifest, run_batch, verify_raw
from etl.db import DEFAULT_DATABASE, REPO_ROOT, connect, connect_server, load_env, run_sql_file
from etl.materialize import ManifestRow

def sql_files() -> list[Path]:
    """Every numbered SQL file (01_schema, 02_views_olap, 03_view_model, ...) in apply order."""
    return sorted(REPO_ROOT.glob("sql/[0-9][0-9]_*.sql"))
FOREIGN_KEYS = [  # (fact column, parent table, parent key)
    ("first_seen_date_key", "dim_date", "date_key"),
    ("source_file_id", "etl_source_file", "source_file_id"),
    ("vehicle_key", "dim_vehicle", "vehicle_key"),
    ("dealer_key", "dim_dealer", "dealer_key"),
    ("location_key", "dim_location", "location_key"),
]


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str
    blocking: bool


def _one(cursor, sql: str, params: tuple = ()):
    cursor.execute(sql, params)
    return cursor.fetchone()


def _manifest_complete(manifest: list[ManifestRow]) -> CheckResult:
    problems = manifest_problems(manifest)
    detail = (f"{len(manifest)} files, {manifest[0].date} to {manifest[-1].date}, no gaps" if not problems
              else "; ".join(problems))
    return CheckResult("manifest_complete", not problems, detail, True)


def _files_loaded(cursor, manifest: list[ManifestRow]) -> CheckResult:
    cursor.execute("SELECT file_sha256 FROM etl_source_file WHERE load_status='LOADED'")
    loaded = {row[0] for row in cursor.fetchall()}
    missing = [m.file_name for m in manifest if m.sha256 not in loaded]
    detail = (f"all {len(manifest)} manifest files LOADED" if not missing
              else f"{len(missing)} of {len(manifest)} not LOADED: {', '.join(missing[:10])}")
    return CheckResult("files_loaded", not missing, detail, True)


def _row_counts_match(cursor, manifest: list[ManifestRow]) -> CheckResult:
    bad = []
    for m in manifest:
        found = _one(cursor, """SELECT s.source_row_count, s.loaded_row_count,
                                  (SELECT COUNT(*) FROM fact_listing f WHERE f.source_file_id = s.source_file_id)
                                FROM etl_source_file s WHERE s.file_sha256=%s AND s.load_status='LOADED'""",
                     (m.sha256,))
        if found is None:
            bad.append(f"{m.file_name} (not loaded)")
        elif not (m.row_count == found[0] == found[1] == found[2]):
            bad.append(f"{m.file_name} (manifest {m.row_count}, source {found[0]}, loaded {found[1]}, fact {found[2]})")
    detail = f"all {len(manifest)} files match" if not bad else f"{len(bad)} mismatched: {'; '.join(bad[:10])}"
    return CheckResult("row_counts_match", not bad, detail, True)


def _fact_total(cursor, manifest: list[ManifestRow]) -> CheckResult:
    fact = _one(cursor, "SELECT COUNT(*) FROM fact_listing")[0]
    expected = sum(m.row_count for m in manifest)
    return CheckResult("fact_total", fact == expected,
                       f"{fact:,} fact rows; manifest {expected:,} rows across {len(manifest)} files", True)


def _no_duplicate_listing_ids(cursor) -> CheckResult:
    dupes = _one(cursor, "SELECT COUNT(*) FROM (SELECT listing_id FROM fact_listing "
                         "GROUP BY listing_id HAVING COUNT(*) > 1) d")[0]
    return CheckResult("no_duplicate_listing_ids", dupes == 0, f"{dupes} repeated listing_id values", True)


def _no_orphan_fks(cursor) -> CheckResult:
    orphans = {}
    for column, parent, key in FOREIGN_KEYS:
        orphans[column] = _one(cursor, f"SELECT COUNT(*) FROM fact_listing f LEFT JOIN {parent} p "
                                       f"ON p.{key} = f.{column} WHERE f.{column} IS NOT NULL AND p.{key} IS NULL")[0]
    detail = ", ".join(f"{column}={count}" for column, count in orphans.items())
    return CheckResult("no_orphan_fks", not any(orphans.values()), f"orphans: {detail}", True)


NULL_RATE_TABLES = ["fact_listing", "dim_vehicle", "dim_dealer", "dim_location"]


def _null_rates(cursor) -> CheckResult:
    lines = ["| Table | Column | NULL share |", "|---|---|---|"]
    for table in NULL_RATE_TABLES:
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() "
                       "AND table_name=%s ORDER BY ordinal_position", (table,))
        columns = [row[0] for row in cursor.fetchall()]
        rates = _one(cursor, "SELECT " + ", ".join(f"AVG(`{c}` IS NULL)" for c in columns) + f" FROM {table}")
        lines += [f"| {table} | {c} | {'n/a' if r is None else f'{float(r):.3f}'} |" for c, r in zip(columns, rates)]
    return CheckResult("null_rates", True, "\n".join(lines), False)


def _target_distribution(cursor) -> CheckResult:
    zeros, ones, nulls = _one(cursor, """SELECT COALESCE(SUM(high_inventory_age = 0), 0),
                                                COALESCE(SUM(high_inventory_age = 1), 0),
                                                COALESCE(SUM(high_inventory_age IS NULL), 0) FROM fact_listing""")
    zeros, ones, nulls = int(zeros), int(ones), int(nulls)
    share = f"{ones / (zeros + ones):.3f}" if zeros + ones else "n/a"
    detail = f"high_inventory_age 0: {zeros:,}; 1: {ones:,}; NULL: {nulls:,}; aged share {share} (of non-NULL)"
    return CheckResult("target_distribution", True, detail, False)


def _last_seen_before_first_seen(cursor) -> CheckResult:
    count = _one(cursor, "SELECT COUNT(*) FROM fact_listing WHERE last_seen_at < first_seen_at")[0]
    detail = f"{count} rows have last_seen_at earlier than first_seen_at (loaded unchanged)"
    return CheckResult("last_seen_before_first_seen", True, detail, False)


def run_checks(conn, manifest: list[ManifestRow]) -> list[CheckResult]:
    """Run all checks in report order; commits at the end to close its read-only transaction."""
    with closing(conn.cursor()) as cursor:
        results = [
            _manifest_complete(manifest),
            _files_loaded(cursor, manifest),
            _row_counts_match(cursor, manifest),
            _fact_total(cursor, manifest),
            _no_duplicate_listing_ids(cursor),
            _no_orphan_fks(cursor),
            _null_rates(cursor),
            _target_distribution(cursor),
            _last_seen_before_first_seen(cursor),
        ]
    conn.commit()
    return results


def write_report(results: list[CheckResult], path: Path) -> None:
    """Markdown: run timestamp, pass/fail table, then each non-blocking check's detail."""
    lines = ["# Reconciliation report", "", f"Run at {datetime.now().isoformat(timespec='seconds')}.", "",
             "| Check | Result | Blocking | Detail |", "|---|---|---|---|"]
    for r in results:
        summary = r.detail if r.blocking else "see below"
        lines.append(f"| {r.name} | {'PASS' if r.passed else 'FAIL'} | {'yes' if r.blocking else 'no'} | {summary} |")
    for r in results:
        if not r.blocking:
            lines += ["", f"## {r.name}", "", r.detail]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def rebuild(database: str, raw_dir: Path) -> None:
    """Drop and recreate `database`, apply the schema (and views if present), then batch-load raw_dir.

    Every raw file is read and hash-checked first, so an evicted or changed file stops the
    rebuild before the existing warehouse is dropped.
    """
    if not re.fullmatch(r"[A-Za-z0-9_]+", database):
        raise ValueError(f"unsafe database name: {database!r}")
    verify_raw(raw_dir)
    with closing(connect_server()) as admin, closing(admin.cursor()) as cursor:
        cursor.execute(f"DROP DATABASE IF EXISTS `{database}`")
        cursor.execute(f"CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    with closing(connect(database)) as conn:
        for path in sql_files():
            run_sql_file(conn, path)
        run_batch(conn, raw_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--report", type=Path, default=Path("docs/reconciliation_report.md"))
    parser.add_argument("--database", default=None, help="defaults to $MYSQL_DATABASE, then cargurus_dw")
    parser.add_argument("--rebuild", action="store_true", help="drop, recreate and reload the database first")
    args = parser.parse_args(argv)
    load_env()
    database = args.database or os.getenv("MYSQL_DATABASE") or DEFAULT_DATABASE
    try:
        if args.rebuild:
            rebuild(database, args.raw)
        manifest = read_manifest(args.raw)
        with closing(connect(database)) as conn:
            results = run_checks(conn, manifest)
        write_report(results, args.report)
    except Exception as err:  # CLI boundary: report any failure and exit non-zero
        print(f"error: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    for r in results:
        print(f"{'PASS' if r.passed else 'FAIL'}  {r.name}: {r.detail.splitlines()[0]}")
    print(f"report: {args.report}")
    return 0 if all(r.passed for r in results if r.blocking) else 1


if __name__ == "__main__":
    raise SystemExit(main())
