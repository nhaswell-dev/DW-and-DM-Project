import pandas as pd
import pytest

from mining.dataset import (CATEGORICAL_FEATURES, NEVER_FEATURES, NUMERIC_FEATURES, TARGET, RareCategoryGrouper,
                            drop_constant, drop_null_target, load_model_dataset)


def test_feature_lists_match_spec_and_exclude_leaks():
    assert len(NUMERIC_FEATURES) == 9 and len(CATEGORICAL_FEATURES) == 11
    assert not (set(NUMERIC_FEATURES) | set(CATEGORICAL_FEATURES)) & NEVER_FEATURES
    assert {"days_on_market", "days_at_dealer", "first_seen_at", "last_seen_at", "seller_id", "listing_id"} <= NEVER_FEATURES


def test_rare_grouper_learns_from_fit_data_only():
    g = RareCategoryGrouper(min_count=2).fit(pd.DataFrame({"make": ["A", "A", "B"]}))
    assert g.transform(pd.DataFrame({"make": ["A", "B", "Z"]}))["make"].tolist() == ["A", "Other", "Other"]


def test_rare_grouper_feature_names():
    g = RareCategoryGrouper(min_count=1).fit(pd.DataFrame({"make": ["A"], "state": ["GA"]}))
    assert list(g.get_feature_names_out()) == ["make", "state"]


def test_drop_null_target_counts():
    df, dropped = drop_null_target(pd.DataFrame({TARGET: [1, None, 0]}))
    assert dropped == 1 and df[TARGET].tolist() == [1, 0] and df[TARGET].dtype == "int64"


def test_drop_constant():
    assert drop_constant(pd.DataFrame({"a": ["x", "x"], "b": ["x", "y"]}), ["a", "b"]) == (["b"], ["a"])


class _StubConn:
    """Mimics a mysql-connector connection: one cursor returning fixed rows."""

    def __init__(self, columns, rows):
        self.columns, self.rows = columns, rows

    def cursor(self):
        stub = self

        class _Cursor:
            description = [(c,) for c in stub.columns]
            def execute(self, sql): pass
            def fetchall(self): return stub.rows
            def close(self): pass
        return _Cursor()


def test_load_model_dataset_keeps_mixed_flags_as_text():
    from tests.test_model_view import MODEL_COLUMNS
    from decimal import Decimal
    base = dict.fromkeys(MODEL_COLUMNS)
    rows = [{**base, "listing_id": "L1", "seller_id": "S", "first_seen_date": "2026-08-11", TARGET: 1,
             "is_franchise_dealer": 1, "has_vehicle_history_report": None, "mileage": Decimal("42000")},
            {**base, "listing_id": "L2", "seller_id": "S", "first_seen_date": "2026-08-11", TARGET: 0,
             "is_franchise_dealer": None, "has_vehicle_history_report": 1, "mileage": None}]
    df = load_model_dataset(_StubConn(MODEL_COLUMNS, [tuple(r[c] for c in MODEL_COLUMNS) for r in rows]))
    assert df["is_franchise_dealer"].tolist() == ["1", "missing"]
    assert df["has_vehicle_history_report"].tolist() == ["missing", "1"]
    assert df["mileage"].tolist()[0] == 42000.0 and df["mileage"].isna().tolist() == [False, True]


@pytest.mark.integration
def test_load_model_dataset_types(test_conn, model_view):
    df = load_model_dataset(test_conn)
    assert len(df) == 4
    assert all(df[c].dtype == "float64" for c in NUMERIC_FEATURES)
    assert not df[CATEGORICAL_FEATURES].isna().any().any()
    assert set(df["is_franchise_dealer"]) <= {"1", "missing"}
    assert set(df["seller_state"]) == {"OH"} and df["seller_id"].tolist() == ["100"] * 4
    assert str(df["first_seen_date"].dtype).startswith("datetime64")
