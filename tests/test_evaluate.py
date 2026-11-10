import math

from mining.evaluate import METRIC_KEYS, best_f1_threshold, evaluate


def test_metric_keys():
    assert list(evaluate([0, 1], [0.2, 0.8], 0.5)) == METRIC_KEYS


def test_perfect_scores():
    m = evaluate([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], 0.5)
    assert m["pr_auc"] == 1.0 and m["roc_auc"] == 1.0 and m["f1"] == 1.0
    assert (m["tn"], m["fp"], m["fn"], m["tp"]) == (2, 0, 0, 2)


def test_known_confusion():
    m = evaluate([0, 0, 1, 1], [0.6, 0.1, 0.7, 0.2], 0.5)
    assert (m["tn"], m["fp"], m["fn"], m["tp"]) == (1, 1, 1, 1)
    assert m["accuracy"] == 0.5 and m["prevalence"] == 0.5 and m["n"] == 4 and m["threshold"] == 0.5


def test_threshold_is_inclusive():
    assert evaluate([0, 1], [0.1, 0.5], 0.5)["tp"] == 1


def test_best_f1_threshold():
    assert best_f1_threshold([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == 0.35


def test_best_f1_threshold_tie_goes_higher():
    # cut at 0.8 -> P=1 R=1/2 F1=2/3; cut at 0.2 -> P=1/2 R=1 F1=2/3 (0.6 and 0.4 are lower): take 0.8
    assert best_f1_threshold([1, 0, 0, 1], [0.2, 0.4, 0.6, 0.8]) == 0.8


def test_single_class_gives_nan_auc():
    m = evaluate([0, 0, 0], [0.1, 0.2, 0.3], 0.5)
    assert math.isnan(m["roc_auc"]) and math.isnan(m["pr_auc"]) and m["f1"] == 0


def test_constant_scores_threshold():
    assert best_f1_threshold([0, 1, 0], [0.2, 0.2, 0.2]) == 0.5
