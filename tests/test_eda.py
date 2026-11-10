import numpy as np
import pandas as pd
import pytest

from mining.dataset import MISSING, TARGET
from mining.eda import aged_share_by, cohort_drift, dealer_concentration, missingness, numeric_medians_by_target


def cohorts(shares: list[float], per_day: int = 100) -> pd.DataFrame:
    rows = []
    for day, share in enumerate(shares):
        aged = round(share * per_day)
        rows += [{"first_seen_date": pd.Timestamp("2026-08-11") + pd.Timedelta(days=day), TARGET: int(i < aged)}
                 for i in range(per_day)]
    return pd.DataFrame(rows)


def test_cohort_drift_detects_decline():
    d = cohort_drift(cohorts(list(np.linspace(0.20, 0.01, 20))))
    assert d["declining"] and d["spearman_rho"] < -0.9 and d["n_cohorts"] == 20
    assert d["max_share"] == pytest.approx(0.20) and d["min_share"] == pytest.approx(0.01)


def test_cohort_drift_flat():
    assert not cohort_drift(cohorts([0.05, 0.15] * 10))["declining"]


def test_dealer_concentration():
    rows = [{"seller_id": "A", TARGET: int(i < 15)} for i in range(30)]
    rows += [{"seller_id": f"S{i}", TARGET: 0} for i in range(100)]
    d = dealer_concentration(pd.DataFrame(rows))
    assert d["n_dealers"] == 101 and d["n_dealers_min"] == 1 and d["share_of_aged_from_top_1pct"] == 1.0
    assert d["median_aged_share_min"] == 0.5 and d["max_aged_share_min"] == 0.5 and d["n_dealers_min_over_25pct"] == 1


def test_aged_share_by_filters_small_groups():
    df = pd.DataFrame({"make": ["A"] * 60 + ["B"] * 10, TARGET: [1] * 30 + [0] * 30 + [1] * 10})
    t = aged_share_by(df, "make")
    assert t["value"].tolist() == ["A"] and t["n"].tolist() == [60] and t["aged_share"].tolist() == [0.5]


def test_aged_share_by_numeric_quintiles():
    df = pd.DataFrame({"mileage": np.arange(500.0), TARGET: (np.arange(500) >= 400).astype(int)})
    t = aged_share_by(df, "mileage")
    assert len(t) == 5 and t["aged_share"].iloc[0] == 1.0 and t["aged_share"].iloc[-1] == 0.0


def test_missingness_counts_missing_label():
    df = pd.DataFrame({"make": ["A", MISSING, "B", MISSING], "mileage": [1.0, np.nan, 2.0, 3.0]})
    assert missingness(df, ["make", "mileage"]).set_index("column")["null_share"].to_dict() == {"make": 0.5,
                                                                                               "mileage": 0.25}


def test_numeric_medians_by_target():
    df = pd.DataFrame({"mileage": [10.0, 20.0, 30.0, 100.0, 200.0], TARGET: [0, 0, 0, 1, 1]})
    m = numeric_medians_by_target(df, ["mileage"])
    assert m.loc["mileage", "median_not_aged"] == 20.0 and m.loc["mileage", "median_aged"] == 150.0
