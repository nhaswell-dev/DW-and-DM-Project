"""Evaluation metrics (PR-AUC first, spec section 8) and the F1-tuned decision threshold."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score)

METRIC_KEYS = ["pr_auc", "roc_auc", "precision", "recall", "f1", "accuracy", "threshold", "n", "prevalence",
               "tn", "fp", "fn", "tp"]
DEFAULT_THRESHOLD = 0.5


def best_f1_threshold(y_true, scores) -> float:
    """Score cut-off (predict positive when score >= cut) that maximizes F1; ties go to the higher cut."""
    y, s = np.asarray(y_true), np.asarray(scores, dtype=float)
    if np.unique(s).size <= 1 or np.unique(y).size <= 1:
        return DEFAULT_THRESHOLD
    precision, recall, thresholds = precision_recall_curve(y, s)
    p, r = precision[:-1], recall[:-1]          # the final point (recall 0) has no threshold
    with np.errstate(divide="ignore", invalid="ignore"):
        f1 = np.where(p + r > 0, 2 * p * r / (p + r), 0.0)
    best = np.flatnonzero(np.isclose(f1, f1.max()))
    return float(thresholds[best].max())


def evaluate(y_true, scores, threshold: float) -> dict[str, float]:
    """All METRIC_KEYS for one set of scores; AUCs are NaN when y_true has a single class."""
    y, s = np.asarray(y_true).astype(int), np.asarray(scores, dtype=float)
    pred = (s >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    two_classes = np.unique(y).size == 2
    return {
        "pr_auc": float(average_precision_score(y, s)) if two_classes else float("nan"),
        "roc_auc": float(roc_auc_score(y, s)) if two_classes else float("nan"),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "accuracy": float(accuracy_score(y, pred)),
        "threshold": float(threshold),
        "n": int(len(y)),
        "prevalence": float(y.mean()) if len(y) else float("nan"),
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
    }
