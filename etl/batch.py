"""Load every file listed in data/raw/MANIFEST.csv, oldest date first (idempotent)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from etl.db import connect
from etl.loader import load_file
from etl.materialize import MANIFEST_NAME, ManifestRow


class ManifestMismatchError(Exception):
    """A raw file's bytes no longer match the hash recorded in MANIFEST.csv."""


@dataclass
class BatchResult:
    loaded: int
    skipped: int
    rows: int


def read_manifest(raw_dir: Path) -> list[ManifestRow]:
    """Manifest rows sorted by date; FileNotFoundError if MANIFEST.csv is missing."""
    path = raw_dir / MANIFEST_NAME
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run python -m etl.materialize first")
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = [ManifestRow(date=r["date"], file_name=r["file_name"], source_folder=r["source_folder"],
                            sha256=r["sha256"], row_count=int(r["row_count"])) for r in csv.DictReader(handle)]
    return sorted(rows, key=lambda r: r.date)


def run_batch(conn, raw_dir: Path) -> BatchResult:
    """Hash-check then load each manifest file; the first error stops the batch and propagates."""
    result = BatchResult(loaded=0, skipped=0, rows=0)
    for entry in read_manifest(raw_dir):
        path = raw_dir / entry.file_name
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != entry.sha256:
            raise ManifestMismatchError(f"{entry.file_name}: SHA-256 differs from MANIFEST.csv; "
                                        "re-run python -m etl.materialize")
        outcome = load_file(conn, path, entry.source_folder)
        if outcome.status == "LOADED":
            result.loaded += 1
            result.rows += outcome.rows
        else:
            result.skipped += 1
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--database", default=None, help="defaults to $MYSQL_DATABASE, then cargurus_dw")
    args = parser.parse_args(argv)
    try:
        with closing(connect(args.database)) as conn:
            result = run_batch(conn, args.raw)
    except Exception as err:  # CLI boundary: report any failure and exit non-zero
        print(f"error: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    print(f"loaded={result.loaded}, skipped={result.skipped}, rows={result.rows}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
