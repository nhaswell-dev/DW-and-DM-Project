import numpy as np
import pandas as pd
import pytest

from mining.dataset import TARGET
from mining.splits import SPLIT_NAMES, make_split


@pytest.fixture
def frame():
    """600 rows: 60 sellers (10 rows each), 10 first-seen dates, about 10% positive."""
    rng = np.random.default_rng(1)
    n = 600
    return pd.DataFrame({
        "seller_id": [f"S{i % 60}" for i in range(n)],
        "first_seen_date": pd.to_datetime("2026-08-11") + pd.to_timedelta(np.arange(n) % 10, unit="D"),
        TARGET: (rng.random(n) < 0.1).astype("int64"),
    })


def test_split_names():
    assert SPLIT_NAMES == ("random", "dealer", "date")


def test_random_split_is_stratified_80_20(frame):
    s = make_split(frame, "random")
    assert len(s.test_idx) == 120 and len(s.train_idx) == 480
    assert abs(frame[TARGET].iloc[s.test_idx].mean() - frame[TARGET].mean()) < 0.02
    assert s.groups is None


def test_dealer_split_never_shares_a_seller(frame):
    s = make_split(frame, "dealer")
    assert not set(frame.seller_id.iloc[s.train_idx]) & set(frame.seller_id.iloc[s.test_idx])
    train = frame.iloc[s.train_idx]
    assert len(s.groups) == len(train)
    for a, b in s.cv.split(train, train[TARGET], s.groups):
        assert not set(train.seller_id.iloc[a]) & set(train.seller_id.iloc[b])


def test_date_split_tests_on_latest_dates(frame):
    s = make_split(frame, "date")
    assert frame.first_seen_date.iloc[s.train_idx].max() < frame.first_seen_date.iloc[s.test_idx].min()
    assert frame.first_seen_date.iloc[s.test_idx].nunique() == 2
    train = frame.iloc[s.train_idx]
    for a, b in s.cv.split(train, train[TARGET], s.groups):
        assert not set(train.first_seen_date.iloc[a]) & set(train.first_seen_date.iloc[b])


def test_splits_are_deterministic(frame):
    assert (make_split(frame, "dealer").test_idx == make_split(frame, "dealer").test_idx).all()


def test_train_and_test_partition_the_rows(frame):
    for name in SPLIT_NAMES:
        s = make_split(frame, name)
        assert sorted(np.concatenate([s.train_idx, s.test_idx]).tolist()) == list(range(len(frame)))


def test_unknown_split_name(frame):
    with pytest.raises(ValueError):
        make_split(frame, "weekly")
