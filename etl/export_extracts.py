"""Write Tableau-ready CSV extracts (spec section 9) to dashboard/extracts/.

- listings.csv: one row per listing from v_listing_flat, with readable labels and band sort keys, so
  Tableau can filter and aggregate it directly (overview, pricing and geography pages).
- Small view extracts for logic that is awkward in Tableau: dealer share, slow-dealer rank, cohort drift.
- Model results from results/*.csv, reshaped for Tableau.

NULL is written as an empty cell, dates as ISO text, shares as fractions in [0, 1].
"""

from __future__ import annotations

import csv
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from etl.db import REPO_ROOT

EXTRACT_DIR = REPO_ROOT / "dashboard" / "extracts"

AGE_BAND_ORDER = {"0-2": 1, "3-5": 2, "6-10": 3, "11-15": 4, "16+": 5}
MILEAGE_BAND_ORDER = {"0-25k": 1, "25-50k": 2, "50-75k": 3, "75-100k": 4, "100-150k": 5, "150k+": 6}
PRICE_BAND_ORDER = {"below_market_2k+": 1, "below_market_0-2k": 2, "above_market_0-2k": 3, "above_market_2k+": 4}

LISTING_COLUMNS = [
    "listing_id", "first_seen_date", "census_region", "seller_state", "seller_id", "make", "model", "body_style",
    "fuel_type", "drivetrain", "vehicle_condition", "model_year", "vehicle_age", "age_band", "age_band_order",
    "mileage", "mileage_band", "mileage_band_order", "price_differential", "price_diff_band", "price_band_order",
    "deal_rating_key", "franchise_label", "history_report_label", "days_on_market", "high_inventory_age",
    "aged_label",
]
_LISTING_SOURCE = [c for c in LISTING_COLUMNS
                   if not c.endswith("_order") and c not in ("franchise_label", "history_report_label", "aged_label")]
LISTINGS_SQL = ("SELECT " + ", ".join(_LISTING_SOURCE + ["is_franchise_dealer", "has_vehicle_history_report"])
                + " FROM v_listing_flat ORDER BY first_seen_date, listing_id")

_PRICE_ORDER_SQL = "CASE price_diff_band " + " ".join(
    f"WHEN '{band}' THEN {order}" for band, order in PRICE_BAND_ORDER.items()) + " END"

VIEW_EXTRACTS = {
    "cohort_drift": "SELECT * FROM v_cohort_drift ORDER BY first_seen_date",
    "segment_concentration": "SELECT * FROM v_aging_by_segment ORDER BY n_listings DESC",
    "price_position": (f"SELECT p.*, {_PRICE_ORDER_SQL} AS price_band_order FROM v_aging_by_price_position p "
                       "ORDER BY deal_rating_key, price_band_order"),
    "slow_dealers": ("SELECT aged_rank, seller_id, seller_type, seller_state, n_listings, n_aged, share_aged, "
                     "avg_days_on_market FROM v_slow_dealers ORDER BY aged_rank, seller_id"),
}


def _cell(value) -> str:
    """CSV text for one value: NULL -> empty, dates -> ISO, everything else -> str."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _flag_label(value, yes: str) -> str:
    return yes if value not in (None, 0, "0") else "Not flagged"


def label_row(row: dict) -> dict:
    """Add readable labels and band sort keys to one v_listing_flat row (no database)."""
    target = row.get("high_inventory_age")
    return {
        **row,
        "aged_label": None if target is None else ("Aged (>30 days)" if int(target) == 1 else "Not aged"),
        "franchise_label": _flag_label(row.get("is_franchise_dealer"), "Franchise"),
        "history_report_label": _flag_label(row.get("has_vehicle_history_report"), "Has history report"),
        "age_band_order": AGE_BAND_ORDER.get(row.get("age_band")),
        "mileage_band_order": MILEAGE_BAND_ORDER.get(row.get("mileage_band")),
        "price_band_order": PRICE_BAND_ORDER.get(row.get("price_diff_band")),
    }


def _write(path: Path, header: list[str], rows) -> int:
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")   # LF, like Git's normalized copy and pandas output
        writer.writerow(header)
        for row in rows:
            writer.writerow([_cell(v) for v in row])
            count += 1
    return count


def export_warehouse(conn, out_dir: Path = EXTRACT_DIR) -> dict[str, int]:
    """Write listings.csv and every VIEW_EXTRACTS file; return the data-row count per extract."""
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    with closing(conn.cursor(dictionary=True)) as cursor:
        cursor.execute(LISTINGS_SQL)
        rows = (label_row(r) for r in cursor.fetchall())
        counts["listings"] = _write(out_dir / "listings.csv", LISTING_COLUMNS,
                                    ([r[c] for c in LISTING_COLUMNS] for r in rows))
    with closing(conn.cursor()) as cursor:
        for stem, sql in VIEW_EXTRACTS.items():
            cursor.execute(sql)
            header = [d[0] for d in cursor.description]
            counts[stem] = _write(out_dir / f"{stem}.csv", header, cursor.fetchall())
    conn.commit()   # close the read-only transaction
    return counts


def write_manifest(counts: dict[str, int], out_dir: Path) -> Path:
    """extracts_manifest.csv: one row per extract with its data-row count and the export time."""
    stamp = datetime.now().isoformat(timespec="seconds")
    path = out_dir / "extracts_manifest.csv"
    _write(path, ["extract", "rows", "exported_at"], ([stem, n, stamp] for stem, n in counts.items()))
    return path


# ---- model results (results/*.csv from the Plan 2 notebooks) ----------------------------------------------

MODEL_LABELS = {"majority": "Majority baseline", "price_only_lr": "Price-only logistic",
                "logistic_regression": "Logistic regression", "random_forest": "Random forest",
                "random_forest_no_price": "Random forest (no price)"}
SPLIT_LABELS = {"random": "Random 80/20", "dealer": "Unseen dealers", "date": "Later dates (Oct 7–20)"}
_CONFUSION_CELLS = [("Not aged", "Not aged", "tn"), ("Not aged", "Aged", "fp"),
                    ("Aged", "Not aged", "fn"), ("Aged", "Aged", "tp")]


def _labelled(frame):
    return frame.assign(model_label=frame["model"].map(MODEL_LABELS), split_label=frame["split"].map(SPLIT_LABELS))


def confusion_long(confusion):
    """Wide tn/fp/fn/tp rows -> 4 rows per (model, split): actual, predicted, count, share of the actual class."""
    rows = []
    for r in confusion.itertuples(index=False):
        totals = {"Not aged": r.tn + r.fp, "Aged": r.fn + r.tp}
        for actual, predicted, cell in _CONFUSION_CELLS:
            count = int(getattr(r, cell))
            rows.append({"model": r.model, "split": r.split, "actual": actual, "predicted": predicted,
                         "count": count, "share_of_actual": count / totals[actual] if totals[actual] else None})
    return _labelled(pd.DataFrame(rows))[["model", "model_label", "split", "split_label", "actual", "predicted",
                                          "count", "share_of_actual"]]


def drivers_top(drivers, top_n: int = 15):
    """Top drivers per (model, split, method): permutation by value, odds ratios by distance from 1 (|log OR|)."""
    groups = []
    for _, group in drivers.groupby(["model", "split", "method"], sort=False):
        strength = np.abs(np.log(group["value"])) if group["method"].iloc[0] == "odds_ratio" else group["value"]
        top = group.assign(_s=strength).sort_values("_s", ascending=False).head(top_n).drop(columns="_s")
        groups.append(top.assign(rank=range(1, len(top) + 1)))
    return _labelled(pd.concat(groups, ignore_index=True))[
        ["model", "model_label", "split", "split_label", "method", "rank", "feature", "value", "std"]]


def export_results(results_dir: Path, out_dir: Path) -> dict[str, int]:
    """Write model_metrics.csv (labelled), confusion_long.csv and drivers_top.csv; return row counts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = {
        "model_metrics": _labelled(pd.read_csv(results_dir / "model_metrics.csv")),
        "confusion_long": confusion_long(pd.read_csv(results_dir / "confusion_matrices.csv")),
        "drivers_top": drivers_top(pd.read_csv(results_dir / "drivers.csv")),
    }
    for stem, table in tables.items():
        table.to_csv(out_dir / f"{stem}.csv", index=False)
    return {stem: len(table) for stem, table in tables.items()}


# ---- command line --------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Export every extract; exit 1 on error or if listings.csv disagrees with the fact table."""
    import argparse
    import os
    import sys

    from etl.db import DEFAULT_DATABASE, connect, load_env

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EXTRACT_DIR)
    parser.add_argument("--results", type=Path, default=REPO_ROOT / "results")
    parser.add_argument("--database", default=None, help="defaults to $MYSQL_DATABASE, then cargurus_dw")
    args = parser.parse_args(argv)
    load_env()
    database = args.database or os.getenv("MYSQL_DATABASE") or DEFAULT_DATABASE
    try:
        with closing(connect(database)) as conn:
            counts = export_warehouse(conn, args.out)
            with closing(conn.cursor()) as cursor:
                cursor.execute("SELECT COUNT(*) FROM fact_listing")
                facts = cursor.fetchone()[0]
            conn.commit()
        counts.update(export_results(args.results, args.out))
        write_manifest(counts, args.out)
    except Exception as err:  # CLI boundary: report any failure and exit non-zero
        print(f"error: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    for stem, n in counts.items():
        print(f"{stem}: {n}")
    if counts["listings"] != facts:
        print(f"error: listings.csv has {counts['listings']} rows but fact_listing has {facts}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
