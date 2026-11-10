"""Results tables written to results/*.csv for the dashboard (spec section 9) and the report."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from etl.db import REPO_ROOT
from mining.dataset import TARGET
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
            if "term" in frame:   # label contrasts with their reference level: "make=Volvo vs Ford"
                frame = frame.assign(feature=[t if not r else f"{t} vs {r}"
                                              for t, r in zip(frame["term"], frame["reference"])])
        elif method == "permutation":
            values, stds = frame["importance_mean"], frame["importance_std"]
        else:
            raise ValueError(f"unknown driver method {method!r}")
        frames.append(pd.DataFrame({"model": model, "split": split, "method": method,
                                    "feature": frame["feature"].to_numpy(), "value": values.to_numpy(),
                                    "std": stds.to_numpy()}))
    return pd.concat(frames, ignore_index=True)


CROSSCHECK_COLUMNS = ["feature", "selected_by", "model_rank", "importance", "aggregate_rank", "spread",
                      "low_value", "low_share", "high_value", "high_share", "aggregate_direction", "lr_direction",
                      "agrees"]


def aggregate_direction(df: pd.DataFrame, feature: str) -> float:
    """+1 if the raw aged share rises with a numeric feature's value (quintiles), -1 if it falls; NaN otherwise."""
    if not pd.api.types.is_numeric_dtype(df[feature]):
        return float("nan")
    bins = pd.qcut(df[feature], 5, duplicates="drop")
    shares = df.groupby(bins, observed=True)[TARGET].mean()      # ordered by bin value, not by share
    if len(shares) < 2:
        return float("nan")
    rho = spearmanr(np.arange(len(shares)), shares.to_numpy())[0]
    return float(np.sign(rho)) if np.isfinite(rho) and rho != 0 else float("nan")


def crosscheck(df: pd.DataFrame, permutation: pd.DataFrame, odds: pd.DataFrame | None = None,
               top_n: int = 5) -> pd.DataFrame:
    """Spec section 8 cross-check of model drivers against the raw aggregates, able to report disagreement.

    Rows are the model's top_n drivers plus the top_n features by raw aged-share spread, so a feature that is
    strong in the aggregates but weak in the model is shown too. For numerics, `agrees` compares the direction
    of the raw aggregate with the sign of the logistic coefficient (a conditional effect), when one is given.
    """
    rows = []
    for rank, driver in enumerate(permutation.itertuples(index=False), start=1):
        shares = aged_share_by(df, driver.feature)
        if shares.empty:
            continue
        high, low = shares.iloc[0], shares.iloc[-1]
        lr = float("nan")
        if odds is not None:
            match = odds[(odds["term"] == driver.feature) & (odds["unit"] == "per 1 SD")]
            if len(match):
                lr = float(np.sign(match["coefficient"].iloc[0]))
        direction = aggregate_direction(df, driver.feature)
        agrees = None if np.isnan(direction) or np.isnan(lr) else bool(direction == lr)
        rows.append({"feature": driver.feature, "model_rank": rank, "importance": driver.importance_mean,
                     "spread": high["aged_share"] - low["aged_share"], "low_value": low["value"],
                     "low_share": low["aged_share"], "high_value": high["value"], "high_share": high["aged_share"],
                     "aggregate_direction": direction, "lr_direction": lr, "agrees": agrees})
    table = pd.DataFrame(rows)
    if table.empty:
        return pd.DataFrame(columns=CROSSCHECK_COLUMNS)
    table["aggregate_rank"] = table["spread"].rank(method="min", ascending=False).astype(int)
    by_model, by_aggregate = table["model_rank"] <= top_n, table["aggregate_rank"] <= top_n
    table = table[by_model | by_aggregate].copy()
    table["selected_by"] = ["both" if m and a else "model" if m else "aggregate"
                            for m, a in zip(by_model[table.index], by_aggregate[table.index])]
    return table[CROSSCHECK_COLUMNS].sort_values("model_rank").reset_index(drop=True)


def write_results(tables: dict[str, pd.DataFrame], results_dir: Path = RESULTS_DIR) -> list[Path]:
    """Write each table to <results_dir>/<key>.csv; return the paths in input order."""
    results_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, table in tables.items():
        path = results_dir / f"{name}.csv"
        table.to_csv(path, index=False)
        paths.append(path)
    return paths
