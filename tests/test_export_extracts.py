import csv
from pathlib import Path

import pandas as pd
import pytest

from etl.db import REPO_ROOT
from etl.export_extracts import (LISTING_COLUMNS, VIEW_EXTRACTS, confusion_long, drivers_top, export_results,
                                 export_warehouse, label_row, write_manifest)

MASKED = ("seller_name", "latitude", "longitude", "street", "phone", "website", "vin")


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    return rows[0], rows[1:]


def test_label_row_labels_and_orders():
    r = label_row({"high_inventory_age": 1, "is_franchise_dealer": None, "has_vehicle_history_report": 1,
                   "age_band": "16+", "mileage_band": "100-150k", "price_diff_band": "below_market_2k+"})
    assert (r["aged_label"], r["franchise_label"], r["history_report_label"]) == (
        "Aged (>30 days)", "Not flagged", "Has history report")
    assert (r["age_band_order"], r["mileage_band_order"], r["price_band_order"]) == (5, 5, 1)
    blank = label_row({"high_inventory_age": None, "age_band": None, "mileage_band": None, "price_diff_band": None,
                       "is_franchise_dealer": 1, "has_vehicle_history_report": None})
    assert blank["aged_label"] is None and blank["franchise_label"] == "Franchise"
    assert blank["history_report_label"] == "Not flagged" and blank["age_band_order"] is None
    assert label_row({"high_inventory_age": 0, "age_band": None, "mileage_band": None, "price_diff_band": None,
                      "is_franchise_dealer": None, "has_vehicle_history_report": None})["aged_label"] == "Not aged"


@pytest.mark.integration
def test_listings_extract(test_conn, model_view, tmp_path):
    counts = export_warehouse(test_conn, tmp_path)
    header, rows = read_csv(tmp_path / "listings.csv")
    assert header == LISTING_COLUMNS and counts["listings"] == len(rows) == 4
    assert set(counts) == {"listings", *VIEW_EXTRACTS}
    assert sorted(r[header.index("aged_label")] for r in rows) == ["Aged (>30 days)", "Aged (>30 days)",
                                                                   "Not aged", "Not aged"]
    assert {r[header.index("first_seen_date")] for r in rows} == {"2026-01-01", "2026-01-02"}


@pytest.mark.integration
def test_nulls_are_empty_cells(test_conn, model_view, tmp_path):
    export_warehouse(test_conn, tmp_path)
    for path in tmp_path.glob("*.csv"):
        cells = {cell for row in read_csv(path)[1] for cell in row}
        assert not {"None", "nan", "NaN", "NULL"} & cells, path.name


@pytest.mark.integration
def test_share_columns_are_fractions(test_conn, model_view, tmp_path):
    export_warehouse(test_conn, tmp_path)
    checked = 0
    for path in tmp_path.glob("*.csv"):
        header, rows = read_csv(path)
        for i, name in enumerate(header):
            if "share" in name:
                for row in rows:
                    if row[i] != "":
                        assert 0.0 <= float(row[i]) <= 1.0, (path.name, name, row[i])
                        checked += 1
    assert checked > 0


@pytest.mark.integration
def test_no_masked_columns(test_conn, model_view, tmp_path):
    export_warehouse(test_conn, tmp_path)
    for path in tmp_path.glob("*.csv"):
        header, _ = read_csv(path)
        assert not [h for h in header if any(m in h for m in MASKED)], path.name


@pytest.mark.integration
def test_manifest_row_counts_match_files(test_conn, model_view, tmp_path):
    counts = export_warehouse(test_conn, tmp_path)
    header, rows = read_csv(write_manifest(counts, tmp_path))
    assert header == ["extract", "rows", "exported_at"]
    for extract, n, _ in rows:
        assert int(n) == len(read_csv(tmp_path / f"{extract}.csv")[1])


def test_confusion_long():
    wide = pd.DataFrame([{"model": "random_forest", "split": "dealer", "tn": 90, "fp": 10, "fn": 4, "tp": 6}])
    long = confusion_long(wide).set_index(["actual", "predicted"])
    assert len(long) == 4 and long.loc[("Aged", "Aged"), "count"] == 6
    assert long.loc[("Aged", "Aged"), "share_of_actual"] == 0.6
    assert long.loc[("Not aged", "Aged"), "share_of_actual"] == 0.1
    assert set(long.model_label) == {"Random forest"} and set(long.split_label) == {"Unseen dealers"}
    assert list(confusion_long(wide).columns) == ["model", "model_label", "split", "split_label", "actual",
                                                  "predicted", "count", "share_of_actual"]


def test_drivers_top_ranks_each_group():
    perm = pd.DataFrame({"model": "random_forest", "split": "random", "method": "permutation",
                         "feature": [f"f{i}" for i in range(20)], "value": [i / 100 for i in range(20)], "std": 0.0})
    top = drivers_top(perm, top_n=15)
    assert len(top) == 15 and top.iloc[0]["feature"] == "f19" and top.iloc[0]["rank"] == 1
    assert top["rank"].tolist() == list(range(1, 16)) and set(top.model_label) == {"Random forest"}


def test_odds_ratios_ranked_by_distance_from_one():
    ors = pd.DataFrame({"model": "logistic_regression", "split": "dealer", "method": "odds_ratio",
                        "feature": ["a", "b", "c"], "value": [1.5, 0.2, 1.05], "std": float("nan")})
    assert drivers_top(ors, top_n=2)["feature"].tolist() == ["b", "a"]


def test_export_results_writes_three_files(tmp_path):
    counts = export_results(REPO_ROOT / "results", tmp_path)
    assert counts == {"model_metrics": 15, "confusion_long": 60,
                      "drivers_top": len(pd.read_csv(tmp_path / "drivers_top.csv"))}
    metrics = pd.read_csv(tmp_path / "model_metrics.csv")
    assert {"model_label", "split_label", "pr_auc"} <= set(metrics.columns)
    assert metrics.loc[(metrics.model == "random_forest") & (metrics.split == "random"), "pr_auc"].round(3).item() == 0.423


@pytest.mark.integration
def test_cli_runs_against_test_database(test_conn, model_view, tmp_path):
    from etl.export_extracts import main
    from tests.conftest import TEST_DATABASE
    assert main(["--out", str(tmp_path), "--database", TEST_DATABASE, "--results", str(REPO_ROOT / "results")]) == 0
    expected = {"listings", *VIEW_EXTRACTS, "model_metrics", "confusion_long", "drivers_top", "extracts_manifest"}
    assert {p.stem for p in tmp_path.glob("*.csv")} == expected
    manifest = dict((e, int(n)) for e, n, _ in read_csv(tmp_path / "extracts_manifest.csv")[1])
    assert manifest["listings"] == 4 and manifest["model_metrics"] == 15


@pytest.mark.integration
def test_csv_uses_lf_line_endings(test_conn, model_view, tmp_path):
    write_manifest(export_warehouse(test_conn, tmp_path), tmp_path)
    for path in tmp_path.glob("*.csv"):
        assert b"\r\n" not in path.read_bytes(), path.name   # Git normalizes to LF (.gitattributes text=auto)
