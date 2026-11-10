"""Train/test splits from spec section 8, each with a matching 5-fold CV for the training rows.

- random: stratified 80/20 holdout, stratified 5-fold CV.
- dealer: 80/20 holdout grouped on seller_id, stratified-group 5-fold CV on seller_id.
- date:   the latest 20% of first-seen dates are test (cohort-shift robustness check),
          stratified-group 5-fold CV on first_seen_date.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold, StratifiedKFold, StratifiedShuffleSplit

from mining.dataset import SEED, TARGET

SPLIT_NAMES = ("random", "dealer", "date")
TEST_SIZE = 0.2
N_FOLDS = 5


@dataclass(frozen=True)
class Split:
    name: str
    train_idx: np.ndarray
    test_idx: np.ndarray
    cv: object
    groups: np.ndarray | None  # groups of the TRAINING rows, passed to cv.split


def make_split(df: pd.DataFrame, name: str, seed: int = SEED) -> Split:
    """Positional train/test indices plus the CV splitter (and groups) for the training rows."""
    y = df[TARGET].to_numpy()
    rows = np.arange(len(df))
    if name == "random":
        train, test = next(StratifiedShuffleSplit(1, test_size=TEST_SIZE, random_state=seed).split(rows, y))
        return Split(name, train, test, StratifiedKFold(N_FOLDS, shuffle=True, random_state=seed), None)
    if name == "dealer":
        sellers = df["seller_id"].to_numpy()
        train, test = next(GroupShuffleSplit(1, test_size=TEST_SIZE, random_state=seed).split(rows, y, sellers))
        return Split(name, train, test, StratifiedGroupKFold(N_FOLDS, shuffle=True, random_state=seed),
                     sellers[train])
    if name == "date":
        dates = df["first_seen_date"].to_numpy()
        distinct = np.sort(np.unique(dates))
        first_test = distinct[len(distinct) - round(TEST_SIZE * len(distinct))]
        train, test = rows[dates < first_test], rows[dates >= first_test]
        return Split(name, train, test, StratifiedGroupKFold(N_FOLDS, shuffle=True, random_state=seed),
                     dates[train])
    raise ValueError(f"unknown split {name!r}; expected one of {SPLIT_NAMES}")
