import shutil

import pytest

from etl.batch import ManifestMismatchError, read_manifest, run_batch
from etl.materialize import ManifestRow
from etl.reconcile import rebuild, run_checks, write_report
from tests.conftest import TEST_DATABASE
from tests.helpers import q, write_manifest

CHECK_ORDER = ["manifest_complete", "files_loaded", "row_counts_match", "fact_total", "no_duplicate_listing_ids", "no_orphan_fks",
               "null_rates", "target_distribution", "last_seen_before_first_seen"]


def by_name(results):
    return {r.name: r for r in results}


def test_clean_load_passes(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)
    results = run_checks(test_conn, read_manifest(two_file_raw))
    assert [r.name for r in results] == CHECK_ORDER
    assert all(x.passed for x in results if x.blocking)
    assert "aged share 0.500" in by_name(results)["target_distribution"].detail


def test_missing_fact_row_fails(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)
    test_conn.cursor().execute("DELETE FROM fact_listing LIMIT 1")
    test_conn.commit()
    r = by_name(run_checks(test_conn, read_manifest(two_file_raw)))
    assert not r["fact_total"].passed and not r["row_counts_match"].passed


def test_unloaded_manifest_entry_fails(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)
    extra = read_manifest(two_file_raw) + [ManifestRow("2026-01-03", "2026-01-03.csv", "x", "0" * 64, 5)]
    assert not by_name(run_checks(test_conn, extra))["files_loaded"].passed


def test_empty_manifest_fails(test_conn):
    r = by_name(run_checks(test_conn, []))
    assert not r["manifest_complete"].passed and r["manifest_complete"].blocking


def test_manifest_with_date_gap_fails(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)
    gap = read_manifest(two_file_raw) + [ManifestRow("2026-01-04", "2026-01-04.csv", "x", "0" * 64, 5)]
    r = by_name(run_checks(test_conn, gap))
    assert not r["manifest_complete"].passed and "2026-01-03" in r["manifest_complete"].detail


def test_null_rates_cover_dimension_columns(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)
    detail = by_name(run_checks(test_conn, read_manifest(two_file_raw)))["null_rates"].detail
    assert "| fact_listing | mileage |" in detail
    assert "| dim_dealer | is_franchise_dealer | 1.000 |" in detail
    assert "| dim_location | census_region | 0.000 |" in detail


def test_rebuild_checks_raw_files_before_dropping(test_conn, two_file_raw):
    run_batch(test_conn, two_file_raw)   # the existing warehouse: 4 rows
    (two_file_raw / "2026-01-02.csv").write_bytes(b"listingId,daysOnMarket,_firstSeenAt\nX,1,2026-01-02 00:00:00\n")
    with pytest.raises(ManifestMismatchError, match="2026-01-02.csv"):
        rebuild(TEST_DATABASE, two_file_raw)
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(4,)]   # nothing was dropped


def test_last_seen_before_first_seen_is_reported_not_failed(test_conn, two_file_raw_with_backwards_row):
    run_batch(test_conn, two_file_raw_with_backwards_row)
    r = by_name(run_checks(test_conn, read_manifest(two_file_raw_with_backwards_row)))
    assert "1" in r["last_seen_before_first_seen"].detail and r["last_seen_before_first_seen"].passed


def test_write_report_lists_checks(test_conn, two_file_raw, tmp_path):
    run_batch(test_conn, two_file_raw)
    report = tmp_path / "report.md"
    write_report(run_checks(test_conn, read_manifest(two_file_raw)), report)
    text = report.read_text()
    assert all(name in text for name in CHECK_ORDER) and "| PASS |" in text


@pytest.mark.integration
def test_two_real_files_reconcile(test_conn, real_raw_dir, tmp_path):   # spec section 11 integration test
    first_two = read_manifest(real_raw_dir)[:2]
    sub = tmp_path / "raw"
    sub.mkdir()
    for m in first_two:
        shutil.copy(real_raw_dir / m.file_name, sub / m.file_name)
    write_manifest(sub, first_two)
    run_batch(test_conn, sub)
    assert all(x.passed for x in run_checks(test_conn, first_two) if x.blocking)
