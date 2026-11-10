"""The modeling dataset (v_model_dataset) and the feature rules from spec section 8."""

from __future__ import annotations

from contextlib import closing

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

SEED = 7050
TARGET = "high_inventory_age"

NUMERIC_FEATURES = ["vehicle_age", "mileage", "accident_count", "owner_count", "seller_rating",
                    "seller_review_count", "price_differential", "images_count", "options_count"]
CATEGORICAL_FEATURES = ["make", "body_style", "fuel_type", "drivetrain", "transmission", "vehicle_condition",
                        "has_vehicle_history_report", "seller_type", "is_franchise_dealer", "seller_state",
                        "deal_rating_key"]

# days_on_market defines the target; days_at_dealer and the seen timestamps leak it; the rest are identifiers.
NEVER_FEATURES = frozenset({"days_on_market", "days_at_dealer", "first_seen_at", "last_seen_at", "first_seen_date",
                            "listing_id", "seller_id", "listing_key", "vehicle_key", "dealer_key", "location_key",
                            TARGET})

MISSING = "missing"
OTHER = "Other"
RARE_MIN_COUNT = 50


def load_model_dataset(conn) -> pd.DataFrame:
    """Read v_model_dataset with clean pandas types (floats with NaN, categorical text with "missing")."""
    with closing(conn.cursor()) as cursor:
        cursor.execute("SELECT * FROM v_model_dataset")
        columns = [d[0] for d in cursor.description]
        # dtype=object keeps MySQL values as-is: otherwise pandas turns a 1/NULL flag column into 1.0/NaN.
        df = pd.DataFrame(cursor.fetchall(), columns=columns, dtype=object)
    for column in NUMERIC_FEATURES:
        df[column] = pd.to_numeric(df[column], errors="coerce").astype("float64")
    for column in CATEGORICAL_FEATURES:
        df[column] = df[column].map(lambda v: MISSING if v is None else str(v)).astype(str)
    df[TARGET] = pd.to_numeric(df[TARGET], errors="coerce")
    df["first_seen_date"] = pd.to_datetime(df["first_seen_date"])
    df["seller_id"] = df["seller_id"].astype(str)
    df["listing_id"] = df["listing_id"].astype(str)
    return df


def drop_null_target(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Rows with a known target (as int), and how many rows were dropped for a NULL target."""
    known = df[df[TARGET].notna()].copy()
    known[TARGET] = known[TARGET].astype("int64")
    return known, len(df) - len(known)


def drop_constant(df: pd.DataFrame, columns: list[str]) -> tuple[list[str], list[str]]:
    """Split columns into (kept, dropped); a column with at most one distinct value is dropped."""
    kept = [c for c in columns if df[c].nunique(dropna=False) > 1]
    return kept, [c for c in columns if c not in kept]


class RareCategoryGrouper(BaseEstimator, TransformerMixin):
    """Map values seen fewer than min_count times during fit (and unseen values) to "Other"."""

    def __init__(self, min_count: int = RARE_MIN_COUNT):
        self.min_count = min_count

    def fit(self, X, y=None):
        frame = pd.DataFrame(X).astype(str)
        self.feature_names_in_ = np.asarray(frame.columns, dtype=object)
        self.kept_ = {column: set(counts[counts >= self.min_count].index)
                      for column, counts in ((c, frame[c].value_counts()) for c in frame.columns)}
        return self

    def transform(self, X):
        frame = pd.DataFrame(X).astype(str)
        frame.columns = self.feature_names_in_
        return pd.DataFrame({column: frame[column].where(frame[column].isin(self.kept_[column]), OTHER)
                             for column in frame.columns}, index=frame.index)

    def get_feature_names_out(self, input_features=None):
        return np.asarray(self.feature_names_in_, dtype=object)
