import numpy as np
import pandas as pd
import pytest

from mining.dataset import CATEGORICAL_FEATURES, NUMERIC_FEATURES, TARGET
from mining.models import MODEL_NAMES, fit_and_evaluate, odds_ratios, permutation_drivers
from mining.splits import make_split

FAST = {"clf__max_depth": [5]}


@pytest.fixture
def frame():
    """800 rows: aged ~70% when mileage > 170k or make == 'B' (15% of rows), ~3% otherwise; the rest is noise.

    The signal covers ~28% of rows, so prevalence is ~22%: imbalanced like the real data (8.6%), which
    leaves room for a model to beat the majority baseline's PR-AUC (= prevalence) by a wide margin.
    """
    rng = np.random.default_rng(7)
    n = 800
    df = pd.DataFrame({c: rng.normal(size=n) for c in NUMERIC_FEATURES})
    for c in CATEGORICAL_FEATURES:
        df[c] = rng.choice(["x", "y"], size=n).astype(object)
    df["mileage"] = rng.uniform(0, 200_000, size=n)
    df["make"] = rng.choice(["A", "B", "C"], size=n, p=[0.425, 0.15, 0.425]).astype(object)
    df["seller_type"] = "DEALER"
    df.loc[rng.random(n) < 0.1, "price_differential"] = np.nan
    signal = (df["mileage"] > 170_000) | (df["make"] == "B")
    df[TARGET] = (rng.random(n) < np.where(signal, 0.7, 0.03)).astype("int64")
    df["seller_id"] = [f"S{i % 80}" for i in range(n)]
    df["first_seen_date"] = pd.to_datetime("2026-08-11") + pd.to_timedelta(np.arange(n) % 10, unit="D")
    return df


def test_model_names():
    assert MODEL_NAMES == ("majority", "price_only_lr", "logistic_regression", "random_forest",
                           "random_forest_no_price")


def test_models_beat_majority(frame):
    s = make_split(frame, "random")
    base = fit_and_evaluate(frame, s, "majority").metrics
    for name in ("logistic_regression", "random_forest"):
        assert fit_and_evaluate(frame, s, name, grid=FAST, n_trees=30).metrics["pr_auc"] > base["pr_auc"] + 0.2
    assert base["recall"] == 0 and base["threshold"] == 0.5
    assert abs(base["pr_auc"] - frame[TARGET].iloc[s.test_idx].mean()) < 1e-9


def test_constant_feature_dropped(frame):
    r = fit_and_evaluate(frame, make_split(frame, "random"), "logistic_regression")
    assert "seller_type" not in r.features and "mileage" in r.features


def test_no_price_model_drops_price_columns(frame):
    s = make_split(frame, "random")
    rf = fit_and_evaluate(frame, s, "random_forest", grid=FAST, n_trees=30)
    r = fit_and_evaluate(frame, s, "random_forest_no_price", n_trees=30, fixed_params=rf.best_params)
    assert not {"price_differential", "deal_rating_key"} & set(r.features)
    assert r.best_params == rf.best_params


def test_price_only_uses_one_feature(frame):
    assert fit_and_evaluate(frame, make_split(frame, "random"), "price_only_lr").features == ["price_differential"]


def test_threshold_ignores_test_labels(frame):
    s = make_split(frame, "random")
    flipped = frame.copy()
    flipped.loc[flipped.index[s.test_idx], TARGET] ^= 1
    assert fit_and_evaluate(frame, s, "logistic_regression").metrics["threshold"] == \
        fit_and_evaluate(flipped, s, "logistic_regression").metrics["threshold"]


def test_unseen_category_at_test_time(frame):
    s = make_split(frame, "random")
    odd = frame.copy()
    odd.loc[odd.index[s.test_idx[:5]], "make"] = "ZZZ"
    for name in ("logistic_regression", "random_forest"):
        assert 0 <= fit_and_evaluate(odd, s, name, grid=FAST, n_trees=30).metrics["pr_auc"] <= 1


def test_dealer_split_runs_grouped_search(frame):
    s = make_split(frame, "dealer")
    r = fit_and_evaluate(frame, s, "random_forest", grid={"clf__max_depth": [3, 5]}, n_trees=20)
    assert r.best_params["clf__max_depth"] in (3, 5) and r.split == "dealer"


def test_drivers_find_the_signal(frame):
    s = make_split(frame, "random")
    rf = fit_and_evaluate(frame, s, "random_forest", grid=FAST, n_trees=30)
    assert set(permutation_drivers(rf, frame, s).feature.head(2)) == {"mileage", "make"}
    ors = odds_ratios(fit_and_evaluate(frame, s, "logistic_regression"), frame, s).set_index("term")
    assert ors.loc["mileage", "odds_ratio"] > 1 and ors.loc["mileage", "unit"] == "per 1 SD"


def test_odds_ratios_are_contrasts_against_the_most_frequent_level(frame):
    s = make_split(frame, "random")
    ors = odds_ratios(fit_and_evaluate(frame, s, "logistic_regression"), frame, s)
    assert list(ors.columns) == ["feature", "term", "reference", "unit", "coefficient", "odds_ratio"]
    make_rows = ors[ors.feature == "make"].set_index("term")
    reference = frame.iloc[s.train_idx]["make"].value_counts().idxmax()
    assert set(make_rows.reference) == {reference} and f"make={reference}" not in make_rows.index
    assert make_rows.loc["make=B", "odds_ratio"] > 1 and make_rows.loc["make=B", "unit"] == f"vs {reference}"
    miss = ors.set_index("term").loc["price_differential missing"]
    assert miss["unit"] == "missing vs present"


def test_missing_indicators_are_not_scaled(frame):
    s = make_split(frame, "random")
    r = fit_and_evaluate(frame, s, "logistic_regression")
    prep = r.pipeline["prep"]
    out = pd.DataFrame(prep.transform(frame.iloc[s.train_idx][r.features]), columns=prep.get_feature_names_out())
    assert set(out["miss__missingindicator_price_differential"].unique()) <= {0.0, 1.0}
