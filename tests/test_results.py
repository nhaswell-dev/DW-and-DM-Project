import pandas as pd
import pytest

from mining.dataset import TARGET
from mining.evaluate import evaluate
from mining.models import ModelResult
from mining.results import confusion_table, crosscheck, drivers_table, metrics_table, write_results

METRIC_COLUMNS = ["model", "split", "pr_auc", "roc_auc", "precision", "recall", "f1", "accuracy", "threshold",
                  "n", "prevalence", "best_params"]


def fake(model: str, split: str) -> ModelResult:
    return ModelResult(model, split, evaluate([0, 1, 1, 0], [0.1, 0.9, 0.4, 0.6], 0.5),
                       {"clf__max_depth": 10}, None, ["mileage"])


def test_metrics_table_shape():
    t = metrics_table([fake("random_forest", "random"), fake("majority", "dealer")])
    assert list(t.columns) == METRIC_COLUMNS and len(t) == 2
    assert t.loc[0, "best_params"] == '{"clf__max_depth": 10}'


def test_confusion_table():
    t = confusion_table([fake("random_forest", "random")])
    assert list(t.columns) == ["model", "split", "tn", "fp", "fn", "tp"]
    assert t.iloc[0][["tn", "fp", "fn", "tp"]].tolist() == [1, 1, 1, 1]


def test_drivers_table():
    perm = pd.DataFrame({"feature": ["mileage"], "importance_mean": [0.2], "importance_std": [0.01]})
    ors = pd.DataFrame({"feature": ["num__mileage"], "coefficient": [0.5], "odds_ratio": [1.65]})
    t = drivers_table([("random_forest", "random", "permutation", perm), ("logistic_regression", "random",
                                                                         "odds_ratio", ors)])
    assert list(t.columns) == ["model", "split", "method", "feature", "value", "std"]
    assert t["value"].tolist() == [0.2, 1.65] and pd.isna(t.loc[1, "std"])


def test_crosscheck_spread():
    df = pd.DataFrame({"make": ["A"] * 100 + ["B"] * 100, TARGET: [1] * 10 + [0] * 90 + [1] * 40 + [0] * 60})
    perm = pd.DataFrame({"feature": ["make"], "importance_mean": [0.3], "importance_std": [0.0]})
    row = crosscheck(df, perm, top_n=5).iloc[0]
    assert (row["low_value"], row["high_value"]) == ("A", "B")
    assert row["spread"] == row["high_share"] - row["low_share"]
    assert row["spread"] == pytest.approx(0.3) and row["importance"] == 0.3


def test_write_results_round_trip(tmp_path):
    paths = write_results({"model_metrics": metrics_table([fake("lr", "random")])}, tmp_path)
    assert paths == [tmp_path / "model_metrics.csv"]
    assert list(pd.read_csv(paths[0]).columns) == METRIC_COLUMNS
