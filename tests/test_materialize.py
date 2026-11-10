from pathlib import Path

import pytest

from etl.materialize import HashMismatchError, MaterializeError, count_rows, materialize
from tests.helpers import write_csv

MAIN = "carguruscom-dataset-main"
MAIN2 = "carguruscom-dataset-main 2"


def export_file(src: Path, folder: str, date: str, rows: list[dict]) -> Path:
    return write_csv(src / folder / "car-listings" / "data" / f"{date}.csv", rows)


def two_exports(tmp_path: Path, second_copy_rows: list[dict]) -> tuple[Path, Path]:
    src, dest = tmp_path / "src", tmp_path / "raw"
    export_file(src, MAIN, "2026-09-01", [{"listingId": "1"}])
    export_file(src, MAIN, "2026-09-02", [{"listingId": "2"}, {"listingId": "3"}])
    export_file(src, MAIN2, "2026-09-02", second_copy_rows)
    return src, dest


def test_overlapping_identical_copies_pick_first_folder(tmp_path):
    src, dest = two_exports(tmp_path, [{"listingId": "2"}, {"listingId": "3"}])
    rows = materialize(src, dest)
    assert [r.date for r in rows] == ["2026-09-01", "2026-09-02"]
    assert rows[1].source_folder == MAIN
    assert [r.row_count for r in rows] == [1, 2]
    assert (dest / "MANIFEST.csv").exists()
    assert (dest / "2026-09-02.csv").read_bytes() == (src / MAIN / "car-listings/data/2026-09-02.csv").read_bytes()


def test_differing_copies_raise_and_write_nothing(tmp_path):
    src, dest = two_exports(tmp_path, [{"listingId": "2"}, {"listingId": "999"}])
    with pytest.raises(HashMismatchError, match="2026-09-02"):
        materialize(src, dest)
    assert not (dest / "MANIFEST.csv").exists() and not list(dest.glob("*.csv"))


def test_flaky_reader_recovers(tmp_path):
    src, dest = two_exports(tmp_path, [{"listingId": "2"}, {"listingId": "3"}])
    failures: dict[Path, int] = {}

    def flaky(path: Path) -> bytes:
        failures[path] = failures.get(path, 0) + 1
        if failures[path] <= 2:
            raise TimeoutError(60, "Operation timed out")
        return path.read_bytes()

    assert len(materialize(src, dest, reader=flaky, base_delay_s=0)) == 2


def test_always_failing_file_aborts_without_manifest(tmp_path):
    src, dest = two_exports(tmp_path, [{"listingId": "2"}, {"listingId": "3"}])

    def dead_for_one_file(path: Path) -> bytes:
        if path.name == "2026-09-01.csv":
            raise TimeoutError(60, "Operation timed out")
        return path.read_bytes()

    with pytest.raises(MaterializeError, match="2026-09-01.csv"):
        materialize(src, dest, reader=dead_for_one_file, base_delay_s=0)
    assert not (dest / "MANIFEST.csv").exists()


def test_no_candidates_fails_and_keeps_existing_manifest(tmp_path):
    src, dest = two_exports(tmp_path, [{"listingId": "2"}, {"listingId": "3"}])
    materialize(src, dest)
    good = (dest / "MANIFEST.csv").read_bytes()
    with pytest.raises(MaterializeError, match="no daily CSVs"):
        materialize(tmp_path / "wrong-folder", dest)
    assert (dest / "MANIFEST.csv").read_bytes() == good


def test_date_gap_fails_without_writing(tmp_path):
    src, dest = tmp_path / "src", tmp_path / "raw"
    export_file(src, MAIN, "2026-09-01", [{"listingId": "1"}])
    export_file(src, MAIN, "2026-09-03", [{"listingId": "3"}])
    with pytest.raises(MaterializeError, match="2026-09-02"):
        materialize(src, dest)
    assert not (dest / "MANIFEST.csv").exists() and not list(dest.glob("*.csv"))


def test_count_rows_handles_quoted_newlines():
    assert count_rows(b'listingId,description\n1,"line one\nline two"\n2,x\n') == 2
