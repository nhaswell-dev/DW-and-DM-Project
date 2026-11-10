"""Baselines, logistic regression and random forest (spec section 8), fitted and scored per split.

Leakage rules enforced here:
- rare-category grouping, imputation and scaling are fitted inside the pipeline, on training rows only;
- the decision threshold is tuned on out-of-fold predictions for the training rows, never on test rows;
- the forest's grid search uses the split's own CV (grouped by dealer or date where the split is).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import MissingIndicator, SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from mining.dataset import CATEGORICAL_FEATURES, NUMERIC_FEATURES, SEED, TARGET, RareCategoryGrouper, drop_constant
from mining.evaluate import DEFAULT_THRESHOLD, best_f1_threshold, evaluate
from mining.splits import Split

MODEL_NAMES = ("majority", "price_only_lr", "logistic_regression", "random_forest", "random_forest_no_price")
RF_GRID = {"clf__max_depth": [10, 20, None], "clf__min_samples_leaf": [5, 20]}
RF_TREES = 200
PRICE_FEATURES = ("price_differential", "deal_rating_key")


@dataclass
class ModelResult:
    model: str
    split: str
    metrics: dict
    best_params: dict
    pipeline: Pipeline
    features: list[str] = field(default_factory=list)


def _candidate_features(name: str) -> tuple[list[str], list[str]]:
    if name == "price_only_lr":
        return ["price_differential"], []
    if name == "random_forest_no_price":
        return ([c for c in NUMERIC_FEATURES if c not in PRICE_FEATURES],
                [c for c in CATEGORICAL_FEATURES if c not in PRICE_FEATURES])
    if name in MODEL_NAMES:
        return list(NUMERIC_FEATURES), list(CATEGORICAL_FEATURES)
    raise ValueError(f"unknown model {name!r}; expected one of {MODEL_NAMES}")


def make_pipeline(name: str, numeric: list[str], categorical: list[str], n_trees: int = RF_TREES) -> Pipeline:
    """Preprocessing ("num" / "cat" parts) plus the classifier for one model name."""
    logistic = name in ("price_only_lr", "logistic_regression")
    numeric_steps = [("impute", SimpleImputer(strategy="median"))]
    if logistic:
        numeric_steps.append(("scale", StandardScaler()))
    parts = []
    if numeric:
        parts.append(("num", Pipeline(numeric_steps), numeric))
        # 0/1 missing flags stay unscaled, so their odds ratio reads "missing vs present"
        parts.append(("miss", MissingIndicator(features="missing-only", error_on_new=False), numeric))
    if categorical:
        parts.append(("cat", Pipeline([("rare", RareCategoryGrouper()),
                                       ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]),
                      categorical))
    if name == "majority":
        clf = DummyClassifier(strategy="prior")
    elif logistic:
        clf = LogisticRegression(class_weight="balanced", max_iter=2000)
    else:
        clf = RandomForestClassifier(n_estimators=n_trees, class_weight="balanced", n_jobs=-1, random_state=SEED)
    return Pipeline([("prep", ColumnTransformer(parts)), ("clf", clf)])


def fit_and_evaluate(df: pd.DataFrame, split: Split, name: str, grid: dict | None = None,
                     n_trees: int = RF_TREES, fixed_params: dict | None = None) -> ModelResult:
    """Fit one model on the split's training rows and score its test rows."""
    train, test = df.iloc[split.train_idx], df.iloc[split.test_idx]
    numeric, categorical = _candidate_features(name)
    numeric, _ = drop_constant(train, numeric)
    categorical, _ = drop_constant(train, categorical)
    features = numeric + categorical
    X_train, y_train = train[features], train[TARGET].to_numpy()
    pipe = make_pipeline(name, numeric, categorical, n_trees)
    best_params: dict = {}

    if name == "random_forest":
        search = GridSearchCV(pipe, grid or RF_GRID, scoring="average_precision", cv=split.cv, refit=True)
        search.fit(X_train, y_train, groups=split.groups)
        pipe, best_params = search.best_estimator_, dict(search.best_params_)
    else:
        if name == "random_forest_no_price" and fixed_params:
            pipe.set_params(**fixed_params)
            best_params = dict(fixed_params)
        pipe.fit(X_train, y_train)

    if name == "majority":
        threshold = DEFAULT_THRESHOLD
    else:
        oof = cross_val_predict(clone(pipe), X_train, y_train, cv=split.cv, groups=split.groups,
                                method="predict_proba")[:, 1]
        threshold = best_f1_threshold(y_train, oof)

    scores = pipe.predict_proba(test[features])[:, 1]
    metrics = evaluate(test[TARGET].to_numpy(), scores, threshold)
    return ModelResult(name, split.name, metrics, best_params, pipe, features)


def odds_ratios(result: ModelResult, df: pd.DataFrame, split: Split) -> pd.DataFrame:
    """Logistic odds ratios with explicit units, largest |coefficient| first.

    - numerics: per 1 SD of the training data
    - missing flags: missing vs present
    - categories: each level vs the most frequent training level of that feature. The encoder keeps every
      level, so single-level coefficients are only pinned down by the penalty; differences between levels
      are what the model identifies, and those are what this reports.
    """
    prep = result.pipeline["prep"]
    coef = dict(zip(prep.get_feature_names_out(), result.pipeline["clf"].coef_[0]))
    rows = []
    for name, value in coef.items():
        part, column = name.split("__", 1)
        if part == "num":
            rows.append((column, column, "", "per 1 SD", value))
        elif part == "miss":
            raw = column.removeprefix("missingindicator_")
            rows.append((raw, f"{raw} missing", "", "missing vs present", value))
    if "cat" in prep.named_transformers_:
        rare, onehot = prep.named_transformers_["cat"]["rare"], prep.named_transformers_["cat"]["onehot"]
        grouped = rare.transform(df.iloc[split.train_idx][list(onehot.feature_names_in_)])
        for column, levels in zip(onehot.feature_names_in_, onehot.categories_):
            reference = grouped[column].value_counts().idxmax()
            base = coef[f"cat__{column}_{reference}"]
            rows += [(column, f"{column}={level}", reference, f"vs {reference}", coef[f"cat__{column}_{level}"] - base)
                     for level in levels if level != reference]
    table = pd.DataFrame(rows, columns=["feature", "term", "reference", "unit", "coefficient"])
    table["odds_ratio"] = np.exp(table["coefficient"])
    return table.reindex(table.coefficient.abs().sort_values(ascending=False).index).reset_index(drop=True)


def permutation_drivers(result: ModelResult, df: pd.DataFrame, split: Split, n_repeats: int = 5) -> pd.DataFrame:
    """Permutation importance (drop in PR-AUC) of each raw input column on the test rows."""
    test = df.iloc[split.test_idx]
    found = permutation_importance(result.pipeline, test[result.features], test[TARGET].to_numpy(),
                                   scoring="average_precision", n_repeats=n_repeats, random_state=SEED)
    table = pd.DataFrame({"feature": result.features, "importance_mean": found.importances_mean,
                          "importance_std": found.importances_std})
    return table.sort_values("importance_mean", ascending=False).reset_index(drop=True)
