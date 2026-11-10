"""EDA statistics for notebooks/01_eda: censoring (cohort drift), dealer concentration, profiles.

Medians live here, not in SQL (MySQL has no median aggregate, spec section 7).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from mining.dataset import MISSING, TARGET

TOP_DEALER_SHARE = 0.01


def cohort_drift(df: pd.DataFrame) -> dict:
    """Daily aged share vs first-seen date; `declining` means a significant negative Spearman trend."""
    daily = df.groupby("first_seen_date")[TARGET].mean().sort_index()
    rho, p_value = spearmanr(np.arange(len(daily)), daily.to_numpy())
    return {"n_cohorts": int(len(daily)), "min_share": float(daily.min()), "max_share": float(daily.max()),
            "spearman_rho": float(rho), "p_value": float(p_value), "declining": bool(rho < 0 and p_value < 0.05)}


def dealer_concentration(df: pd.DataFrame, min_listings: int = 20) -> dict:
    """How concentrated aging is in a few dealers (spec section 2: a small set of slow dealers)."""
    per = df.groupby("seller_id")[TARGET].agg(n="size", aged="sum")
    top_k = max(1, round(TOP_DEALER_SHARE * len(per)))
    top_aged = per["aged"].sort_values(ascending=False).head(top_k).sum()
    big = per[per["n"] >= min_listings]
    share = big["aged"] / big["n"]
    return {
        "n_dealers": int(len(per)),
        "n_dealers_min": int(len(big)),
        "share_of_aged_from_top_1pct": float(top_aged / per["aged"].sum()) if per["aged"].sum() else float("nan"),
        "median_aged_share_min": float(share.median()) if len(big) else float("nan"),
        "max_aged_share_min": float(share.max()) if len(big) else float("nan"),
        "n_dealers_min_over_25pct": int((share > 0.25).sum()),
    }


def missingness(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Share of each column that is NaN or the "missing" category label."""
    shares = [float((df[c].isna() | (df[c] == MISSING)).mean()) for c in columns]
    return pd.DataFrame({"column": columns, "null_share": shares})


def numeric_medians_by_target(df: pd.DataFrame, numeric: list[str]) -> pd.DataFrame:
    """Median of each numeric column for not-aged (0) and aged (1) listings."""
    medians = df.groupby(TARGET)[numeric].median().T
    return medians.rename(columns={0: "median_not_aged", 1: "median_aged"})[["median_not_aged", "median_aged"]]


def aged_share_by(df: pd.DataFrame, column: str, min_count: int = 50) -> pd.DataFrame:
    """Aged share per value (numerics cut into quintiles), groups with >= min_count rows, highest first."""
    key = df[column]
    if pd.api.types.is_numeric_dtype(key):
        key = pd.qcut(key, 5, duplicates="drop").astype(str)
    grouped = df.groupby(key, dropna=True)[TARGET].agg(n="size", aged_share="mean").reset_index()
    grouped.columns = ["value", "n", "aged_share"]
    grouped = grouped[grouped["n"] >= min_count]
    return grouped.sort_values("aged_share", ascending=False).reset_index(drop=True)
