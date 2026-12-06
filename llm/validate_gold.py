"""Run every gold query on MySQL (cargurus_dw) and on the SQLite export, and check the results match.

    python -m llm.validate_gold                          # questions + examples, data/cargurus_dw.sqlite

Cross-engine tolerance is 2e-4, not the 1e-6 used for scoring: MySQL returns AVG() of an integer column
as a DECIMAL with 4 decimal places (div_precision_increment), SQLite as a full double. On NRP, gold and
predicted queries both run on SQLite, so scoring keeps 1e-6.

Also warns when a LIMIT k query has a tie between rows k and k+1 (the answer would depend on tie-breaking).
Exits 1 if any query fails or differs.
"""

from __future__ import annotations

import argparse
import json
import re
from contextlib import closing
from pathlib import Path

from etl.db import REPO_ROOT, connect
from llm.text2sql_eval import execute, results_match

LLM_DIR = REPO_ROOT / "llm"
CROSS_ENGINE_TOL = 2e-4
_LIMIT = re.compile(r"\bLIMIT\s+(\d+)\s*$", re.IGNORECASE)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def mysql_rows(conn, sql: str):
    try:
        with closing(conn.cursor()) as cursor:
            cursor.execute(sql)
            return cursor.fetchall(), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


def boundary_tie(db: Path, sql: str) -> bool:
    """True if a 'LIMIT k' query's row k and row k+1 have the same last column (the ranking value)."""
    match = _LIMIT.search(sql.strip())
    if not match:
        return False
    k = int(match.group(1))
    rows, error = execute(db, _LIMIT.sub(f"LIMIT {k + 1}", sql.strip()))
    return not error and len(rows) > k and rows[k - 1][-1] == rows[k][-1]


def validate(items: list[dict], conn, db: Path) -> list[dict]:
    report = []
    for item in items:
        my, my_err = mysql_rows(conn, item["gold_sql"])
        lite, lite_err = execute(db, item["gold_sql"])
        ok = my_err is None and lite_err is None and bool(lite) and \
            results_match(lite, my, ordered=item.get("ordered", False), tol=CROSS_ENGINE_TOL)
        report.append({"id": item["id"], "ok": ok, "rows": None if lite is None else len(lite),
                       "mysql_error": my_err, "sqlite_error": lite_err,
                       "tie": boundary_tie(db, item["gold_sql"]),
                       "mysql_sample": (my or [])[:3], "sqlite_sample": (lite or [])[:3]})
    conn.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate gold SQL on MySQL and SQLite.")
    parser.add_argument("--db", type=Path, default=REPO_ROOT / "data" / "cargurus_dw.sqlite")
    parser.add_argument("--database", default=None, help="MySQL database (default cargurus_dw)")
    args = parser.parse_args(argv)
    failures = 0
    with closing(connect(args.database)) as conn:
        for name in ("questions.jsonl", "examples.jsonl"):
            report = validate(load_jsonl(LLM_DIR / name), conn, args.db)
            passed = sum(r["ok"] for r in report)
            print(f"{name}: {passed}/{len(report)} gold queries run on both engines with matching results")
            for r in report:
                if not r["ok"]:
                    failures += 1
                    print(f"  FAIL {r['id']}: mysql_error={r['mysql_error']} sqlite_error={r['sqlite_error']}\n"
                          f"       mysql={r['mysql_sample']}\n       sqlite={r['sqlite_sample']}")
                if r["tie"]:
                    print(f"  WARN {r['id']}: tie at the LIMIT boundary")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
