"""Copy one canonical CSV per date out of the overlapping iCloud export folders.

The raw exports live in CS_DW_DataWarehousing/carguruscom-dataset-main*/ and are
iCloud "dataless" placeholders, so reads can time out while macOS downloads them.
Every candidate is read (with retries) and hash-checked before anything is
written, so a failed run never leaves a partial data/raw/ with a MANIFEST.csv.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

CANDIDATE_GLOB = "carguruscom-dataset-main*/car-listings/data/????-??-??.csv"
MANIFEST_NAME = "MANIFEST.csv"
MANIFEST_FIELDS = ["date", "file_name", "source_folder", "sha256", "row_count"]

Reader = Callable[[Path], bytes]


class MaterializeError(Exception):
    """A source file could not be read or the copies disagree."""


class HashMismatchError(MaterializeError):
    """Two export folders hold different bytes for the same date."""


@dataclass(frozen=True)
class ManifestRow:
    date: str
    file_name: str
    source_folder: str
    sha256: str
    row_count: int


def discover_candidates(source_root: Path) -> dict[str, list[Path]]:
    """Map each date to its CSV copies across export folders, sorted by folder name."""
    by_date: dict[str, list[Path]] = {}
    for path in source_root.glob(CANDIDATE_GLOB):
        by_date.setdefault(path.stem, []).append(path)
    return {date: sorted(paths, key=lambda p: p.parents[2].name) for date, paths in sorted(by_date.items())}


def missing_dates(dates: list[str]) -> list[str]:
    """ISO dates absent between the earliest and latest of `dates` (the exports are daily)."""
    if not dates:
        return []
    have = {date.fromisoformat(d) for d in dates}
    day, last, gaps = min(have), max(have), []
    while day <= last:
        if day not in have:
            gaps.append(day.isoformat())
        day += timedelta(days=1)
    return gaps


def read_bytes_with_retry(path: Path, attempts: int = 6, base_delay_s: float = 2.0,
                          reader: Reader = Path.read_bytes) -> bytes:
    """Read a file, backing off base_delay_s * 2**i after each TimeoutError/OSError."""
    last_error: Exception | None = None
    for i in range(attempts):
        try:
            return reader(path)
        except (TimeoutError, OSError) as err:
            last_error = err
            if i < attempts - 1:
                time.sleep(base_delay_s * 2 ** i)
    raise MaterializeError(
        f"could not read {path} after {attempts} attempts ({last_error}); "
        f"in Finder, right-click the folder and choose Download Now, then re-run"
    )


def count_rows(data: bytes) -> int:
    """Number of CSV data rows (quoted newlines inside a field do not start a new row)."""
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    next(reader, None)
    return sum(1 for row in reader if row)


def materialize(source_root: Path, dest_dir: Path, reader: Reader = Path.read_bytes,
                base_delay_s: float = 2.0) -> list[ManifestRow]:
    """Write dest_dir/YYYY-MM-DD.csv per date plus MANIFEST.csv, or raise and write nothing."""
    candidates = discover_candidates(source_root)
    if not candidates:
        raise MaterializeError(f"no daily CSVs found under {source_root}/{CANDIDATE_GLOB}; check --source")
    gaps = missing_dates(list(candidates))
    if gaps:
        raise MaterializeError(f"{len(gaps)} dates missing from the exports: {', '.join(gaps[:10])}")
    chosen: list[tuple[ManifestRow, bytes]] = []
    for day, paths in candidates.items():
        copies = [(path, read_bytes_with_retry(path, base_delay_s=base_delay_s, reader=reader)) for path in paths]
        hashes = {hashlib.sha256(data).hexdigest() for _, data in copies}
        if len(hashes) > 1:
            folders = ", ".join(path.parents[2].name for path, _ in copies)
            raise HashMismatchError(f"{day}: copies differ across export folders ({folders})")
        first_path, data = copies[0]
        row = ManifestRow(date=day, file_name=f"{day}.csv", source_folder=first_path.parents[2].name,
                          sha256=hashes.pop(), row_count=count_rows(data))
        chosen.append((row, data))

    dest_dir.mkdir(parents=True, exist_ok=True)
    for row, data in chosen:
        (dest_dir / row.file_name).write_bytes(data)
    temp = dest_dir / f".{MANIFEST_NAME}.tmp"
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(asdict(row) for row, _ in chosen)
    os.replace(temp, dest_dir / MANIFEST_NAME)
    return [row for row, _ in chosen]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=Path("CS_DW_DataWarehousing"))
    parser.add_argument("--dest", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    try:
        rows = materialize(args.source, args.dest)
    except MaterializeError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"{len(rows)} dates, {sum(r.row_count for r in rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
