"""Results tables written to results/*.csv for the dashboard (spec section 9) and the report."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from etl.db import REPO_ROOT
from mining.eda import aged_share_by

RESULTS_DIR = REPO_ROOT / "results"
METRIC_COLUMNS = ["pr_auc", "roc_auc", "precision", "recall", "f1", "accuracy", "threshold", "n", "prevalence"]


def metrics_table(results: list) -> pd.DataFrame:
    """One row per (model, split) with the headline metrics; best_params as JSON text."""
    return pd.DataFrame([{"model": r.model, "split": r.split, **{k: r.metrics[k] for k in METRIC_COLUMNS},
                          "best_params": json.dumps(r.best_params, sort_keys=True, default=str)} for r in results])


def confusion_table(results: list) -> pd.DataFrame:
    """Test-set confusion counts per (model, split)."""
    return pd.DataFrame([{"model": r.model, "split": r.split, **{k: r.metrics[k] for k in ("tn", "fp", "fn", "tp")}}
                         for r in results])


def drivers_table(rows: list[tuple[str, str, str, pd.DataFrame]]) -> pd.DataFrame:
    """Stack odds ratios and permutation importances into (model, split, method, feature, value, std)."""
    frames = []
    for model, split, method, frame in rows:
        if method == "odds_ratio":
            values, stds = frame["odds_ratio"], pd.Series([float("nan")] * len(frame))
        elif method == "permutation":
            values, stds = frame["importance_mean"], frame["importance_std"]
        else:
            raise ValueError(f"unknown driver method {method!r}")
        frames.append(pd.DataFrame({"model": model, "split": split, "method": method,
                                    "feature": frame["feature"].to_numpy(), "value": values.to_numpy(),
                                    "std": stds.to_numpy()}))
    return pd.concat(frames, ignore_index=True)


def crosscheck(df: pd.DataFrame, permutation: pd.DataFrame, top_n: int = 5) -> pd.DataFrame:
    """Spec section 8 cross-check: for the top model drivers, the aged-share spread in the raw aggregates."""
    rows = []
    for _, driver in permutation.head(top_n).iterrows():
        shares = aged_share_by(df, driver["feature"])
        if shares.empty:
            continue
        high, low = shares.iloc[0], shares.iloc[-1]
        rows.append({"feature": driver["feature"], "importance": driver["importance_mean"],
                     "low_value": low["value"], "low_share": low["aged_share"],
                     "high_value": high["value"], "high_share": high["aged_share"],
                     "spread": high["aged_share"] - low["aged_share"]})
    return pd.DataFrame(rows, columns=["feature", "importance", "low_value", "low_share", "high_value",
                                       "high_share", "spread"])


def write_results(tables: dict[str, pd.DataFrame], results_dir: Path = RESULTS_DIR) -> list[Path]:
    """Write each table to <results_dir>/<key>.csv; return the paths in input order."""
    results_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, table in tables.items():
        path = results_dir / f"{name}.csv"
        table.to_csv(path, index=False)
        paths.append(path)
    return paths
