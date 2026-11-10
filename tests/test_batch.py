import pytest

from etl.batch import BatchResult, ManifestMismatchError, read_manifest, run_batch
from tests.helpers import q


def test_batch_is_idempotent(test_conn, two_file_raw):
    assert run_batch(test_conn, two_file_raw) == BatchResult(loaded=2, skipped=0, rows=4)
    assert run_batch(test_conn, two_file_raw) == BatchResult(loaded=0, skipped=2, rows=0)
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(4,)]


def test_tampered_file_stops_before_loading_it(test_conn, two_file_raw):
    (two_file_raw / "2026-01-02.csv").write_bytes(b"listingId,daysOnMarket,_firstSeenAt\nX,1,2026-01-02 00:00:00\n")
    with pytest.raises(ManifestMismatchError, match="2026-01-02.csv"):
        run_batch(test_conn, two_file_raw)
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing WHERE listing_id='X'") == [(0,)]


def test_missing_manifest(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_manifest(tmp_path)


def test_manifest_rows_are_sorted_and_typed(two_file_raw):
    rows = read_manifest(two_file_raw)
    assert [(r.date, r.row_count, r.source_folder) for r in rows] == [
        ("2026-01-01", 2, "carguruscom-dataset-main"), ("2026-01-02", 2, "carguruscom-dataset-main")]
