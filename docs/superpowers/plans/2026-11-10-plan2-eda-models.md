# Plan 2: EDA and Models — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce the week-2 deliverables from the loaded warehouse: an EDA notebook (censoring and dealer checks), and logistic regression and random forest classifiers for `high_inventory_age`. Both models are evaluated against baselines on random, dealer-grouped and date splits, and the results CSVs feed the dashboard and report.

**Architecture:**
1. `sql/03_view_model.sql` defines `v_model_dataset`, the only table the models read. It contains no leaky columns by construction.
2. A small tested Python package, `mining/`, holds everything with logic:
   - `dataset`: loading and feature lists
   - `splits`
   - `evaluate`: metrics and threshold tuning
   - `models`: pipelines, fitting, drivers
   - `eda`: censoring and concentration statistics
   - `results`: CSV writers and the driver cross-check
3. The two notebooks are thin. They call `mining`, show tables and figures, and hold the narrative.

**Tech Stack:**
- Python 3.15.2 venv, MySQL 26.7 (`cargurus_dw`, built by Plan 1)
- pandas 3.1.1, numpy 2.5.4, scipy 1.18.1, scikit-learn 1.9.1, matplotlib 3.11.2
- JupyterLab 4.6.6 + ipykernel 7.4.0 + nbconvert 7.17.2 (all arm64 wheels on 3.15; PyYAML builds from source)

**Spec:** `docs/superpowers/specs/2026-11-07-cargurus-dw-design.md` (sections 1, 2, 7, 8, 11, 12, 14)

**Later plans (not in this one):** Plan 3 extracts and Tableau, Plan 4 text-to-SQL LLM (go/no-go 2026-11-21).

## Global Constraints

- **Python:** always `.venv/bin/python`, `.venv/bin/pip` and `.venv/bin/jupyter`. Never bare `python3`.
- **Database:** read `cargurus_dw` through `etl.db.connect()`, and tests use `cargurus_dw_test`. Never print connection parameters. A MySQL "Operation not permitted" from Claude's shell is the sandbox: re-run that command with the sandbox disabled.
- **Seed:** `SEED = 7050` for every split, CV shuffle, model and permutation.
- **Target:** `high_inventory_age`. Rows with a NULL target are dropped and **counted**. There are 0 in the current data.
- **Numeric features (spec §8):** `vehicle_age, mileage, accident_count, owner_count, seller_rating, seller_review_count, price_differential, images_count, options_count`
- **Categorical features (spec §8):** `make, body_style, fuel_type, drivetrain, transmission, vehicle_condition, has_vehicle_history_report, seller_type, is_franchise_dealer, seller_state, deal_rating_key`
- **Never features:** `days_on_market` (defines the target), `days_at_dealer` (≥ days on market in 87.5% of rows, so it leaks), `first_seen_at`, `last_seen_at` (days on market ≥ observed days in 100% of rows), and the identifiers `listing_id`, `seller_id`, `listing_key`, `vehicle_key`, `dealer_key`, `location_key`.
- **Missing values:**
  - Categorical NULL becomes the category `"missing"`. The flags `is_franchise_dealer` and `has_vehicle_history_report` only ever hold 1 or blank; no "false" exists in 66,103 rows. Their categories are `"1"` / `"missing"`, described in prose as "flagged" / "not flagged".
  - Numeric NULL becomes NaN, then median imputation plus a missing-indicator column. `price_differential` is NULL only when `deal_rating_key = 'NA'` (12,134 of the 14,650 NA rows).
- **Rare categories:** in every categorical feature, values with fewer than **50 training rows** become `"Other"`. The grouping is fitted on the training portion only, and unseen values become `"Other"`.
- **Constant features** (one distinct value in the training data, e.g. `seller_type` is always `DEALER`) are dropped before fitting, and reported.
- **Primary metric:** PR-AUC = `sklearn.metrics.average_precision_score`.
- **Threshold:** maximize F1 on **out-of-fold predictions on the training portion**, never on test data. The majority baseline uses a fixed 0.5.
- **Splits:** `random` (stratified 80/20), `dealer` (grouped 80/20 on `seller_id`) and `date` (the last 14 of the 71 first-seen dates are test). Each split carries a matching 5-fold CV for the training portion.
- **Medians** are computed in pandas, never SQL.
- **Real-data reference values** (from Plan 1):
  - 66,103 rows, aged share 0.0856, days-on-market median 7
  - 19,614 dealers, 257 with ≥ 20 listings
  - 71 cohorts, 2026-08-11 → 2026-10-20, with a daily aged share from 0.025 to 0.278
- **Price position:** in CarGurus data a **positive** `price_differential` means priced **below** market. The most-below-market band ages the most (0.149 vs 0.076), probably because stale listings get price cuts. Every place that interprets price position says this.
- **Outputs (tracked in git):** `results/*.csv` and `results/figures/*.png`. Both notebooks are committed **with outputs**, executed by nbconvert.
- **SQL files:** never put a `;` inside a comment or string literal, because statements split on `;` at line end.
- **Git:** stage only the named files, never `git add -A`. Commit messages carry no attribution lines. Work on branch `plan2-eda-models`, cut from `master`.

## Review Focus

1. **Leaky columns reach a model.** The feature lists and the view must make it impossible. Tested in Task 1 (the view has no `days_on_market`, `days_at_dealer` or timestamps) and Task 2 (the feature lists don't intersect the never-features).
2. **A dealer lands on both sides of the dealer split.** This applies to the holdout and to every CV fold. Tested in Task 3.
3. **Rare grouping or threshold tuning sees test data.** Then the scores are optimistic. Tested in Task 2 (the grouper learns from train only, and unseen values become `"Other"`) and Task 5 (`test_threshold_ignores_test_labels`).
4. **MySQL types leak into pandas.** `Decimal` columns or `None` in categoricals break scikit-learn. Tested in Task 2 by an integration test on `cargurus_dw_test` that checks dtypes.
5. **Degenerate inputs crash evaluation.** A single-class fold, constant scores (majority baseline) or an all-NaN numeric column should return NaN metrics or impute, not raise. Tested in Task 4 and Task 5.

---

### Task 1: Model view, plus the two spec §7 gaps from Plan 1

**Files:**
- Create: `sql/03_view_model.sql`, `tests/test_model_view.py`
- Modify: `sql/02_views_olap.sql` (`v_listing_flat` gains `age_band`; `v_slow_dealers` gains `aged_rank`), `etl/reconcile.py` (`rebuild` applies every `sql/*.sql` in name order), `tests/test_views.py`

**Interfaces:**
- Produces: the view `v_model_dataset` with exactly these columns, in order:
  `listing_id, seller_id, first_seen_date, high_inventory_age, vehicle_age, mileage, accident_count, owner_count, seller_rating, seller_review_count, price_differential, images_count, options_count, make, body_style, fuel_type, drivetrain, transmission, vehicle_condition, has_vehicle_history_report, seller_type, is_franchise_dealer, seller_state, deal_rating_key`
  It has one row per fact row, including rows with a NULL target, and is built on `v_listing_flat`.
- Produces: `etl.reconcile.sql_files() -> list[Path]`: `sorted(REPO_ROOT.glob("sql/[0-9][0-9]_*.sql"))`. `rebuild` applies each in order, replacing `SCHEMA_SQL` / `VIEWS_SQL`.
- `age_band` from `vehicle_age`: `<= 2` → `'0-2'` (so -1 for next-model-year cars lands here), `3–5` → `'3-5'`, `6–10` → `'6-10'`, `11–15` → `'11-15'`, `>= 16` → `'16+'`, NULL → NULL.
- `aged_rank` = `RANK() OVER (ORDER BY share_aged DESC, n_listings DESC)`.

- [ ] **Step 1: Create the branch.** Run `git checkout -b plan2-eda-models master`.
- [ ] **Step 2: Write the failing tests:**

  ```python
  # tests/test_model_view.py, fixture: two_file_raw loaded with run_batch, then 02 and 03 applied
  MODEL_COLUMNS = [...]  # the exact list above
  def test_model_view_columns(test_conn, model_view): assert cols(test_conn, "v_model_dataset") == MODEL_COLUMNS
  def test_model_view_has_no_leaky_columns(test_conn, model_view):
      assert not {"days_on_market", "days_at_dealer", "first_seen_at", "last_seen_at", "listing_key"} & set(cols(test_conn, "v_model_dataset"))
  def test_model_view_one_row_per_fact(test_conn, model_view):
      assert q(test_conn, "SELECT COUNT(*) FROM v_model_dataset") == q(test_conn, "SELECT COUNT(*) FROM fact_listing")
  def test_sql_files_in_order(): assert [p.name for p in sql_files()] == ["01_schema.sql", "02_views_olap.sql", "03_view_model.sql"]

  # tests/test_views.py (existing view_data fixture)
  def test_age_band(test_conn, view_data):   # A1 is a 2022 car seen in 2026; B3 is a 2027 model
      assert dict(q(test_conn, "SELECT listing_id, age_band FROM v_listing_flat WHERE listing_id IN ('A1','B3')")) == {"A1": "3-5", "B3": "0-2"}
  def test_slow_dealers_ranked(test_conn, view_data):
      assert q(test_conn, "SELECT seller_id, aged_rank FROM v_slow_dealers") == [("A", 1)]
  ```

  Move `cols()` from `tests/test_schema.py` into `tests/helpers.py` so that both modules import it.
- [ ] **Step 3: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_model_view.py tests/test_views.py -v`. Expected: the new tests FAIL (view missing, unknown column, ImportError on `sql_files`). The old ones pass.
- [ ] **Step 4: Implement.** Write `03_view_model.sql` as `CREATE OR REPLACE VIEW v_model_dataset AS SELECT <columns> FROM v_listing_flat`, add the two columns to `02`, and add `sql_files()`.
- [ ] **Step 5: Run the tests and confirm they pass.** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 6: Rebuild the real warehouse.** Run `.venv/bin/python -m etl.reconcile --rebuild --raw data/raw --report docs/reconciliation_report.md`. Expected: exit 0, and `SELECT COUNT(*) FROM v_model_dataset` = 66103.
- [ ] **Step 7: Commit.**

  ```bash
  git add sql/02_views_olap.sql sql/03_view_model.sql etl/reconcile.py tests/test_model_view.py tests/test_views.py tests/test_schema.py tests/helpers.py docs/reconciliation_report.md
  git commit -m "Add v_model_dataset, age_band and slow-dealer rank; rebuild applies every sql file"
  ```

### Task 2: Dataset loading and feature hygiene

**Files:**
- Create: `mining/__init__.py`, `mining/dataset.py`, `tests/test_dataset.py`
- Modify: `requirements.txt` (add the eight pins in Tech Stack). Install them with `.venv/bin/pip install -r requirements.txt` (needs network, so the sandbox is disabled).

**Interfaces:**
- Produces, in `mining.dataset`:
  - `SEED = 7050`, `TARGET = "high_inventory_age"`, `NUMERIC_FEATURES: list[str]`, `CATEGORICAL_FEATURES: list[str]` (exactly the Global Constraints lists)
  - `NEVER_FEATURES: frozenset[str]`
  - `MISSING = "missing"`, `OTHER = "Other"`, `RARE_MIN_COUNT = 50`
  - `load_model_dataset(conn) -> pd.DataFrame`. It reads `SELECT * FROM v_model_dataset` with a cursor (not `pd.read_sql`), then:
    - numerics → `float64`, with NULL → NaN
    - categoricals → `str`, with NULL → `"missing"` and integers as text (`1` → `"1"`)
    - `first_seen_date` → `datetime64`, and `seller_id` → `str`
  - `drop_null_target(df) -> tuple[pd.DataFrame, int]`: returns the rows with a non-NULL target and the number dropped. The target becomes `int`.
  - `drop_constant(df, columns: list[str]) -> tuple[list[str], list[str]]`: returns (kept, dropped). A column is dropped when it has ≤ 1 distinct value.
  - `class RareCategoryGrouper(BaseEstimator, TransformerMixin)` with `__init__(self, min_count: int = RARE_MIN_COUNT)`. `fit(X)` learns, per column, the values with ≥ `min_count` rows. `transform(X)` maps every other value, including unseen ones, to `"Other"`. It implements `get_feature_names_out`.

- [ ] **Step 1: Write the failing tests:**

  ```python
  def test_feature_lists_match_spec_and_exclude_leaks():
      assert len(NUMERIC_FEATURES) == 9 and len(CATEGORICAL_FEATURES) == 11
      assert not (set(NUMERIC_FEATURES) | set(CATEGORICAL_FEATURES)) & NEVER_FEATURES
      assert {"days_on_market", "days_at_dealer", "first_seen_at", "last_seen_at", "seller_id", "listing_id"} <= NEVER_FEATURES

  def test_rare_grouper_learns_from_fit_data_only():
      g = RareCategoryGrouper(min_count=2).fit(pd.DataFrame({"make": ["A", "A", "B"]}))
      assert g.transform(pd.DataFrame({"make": ["A", "B", "Z"]}))["make"].tolist() == ["A", "Other", "Other"]

  def test_drop_null_target_counts():
      df, dropped = drop_null_target(pd.DataFrame({TARGET: [1, None, 0]}))
      assert dropped == 1 and df[TARGET].tolist() == [1, 0]

  def test_drop_constant():
      assert drop_constant(pd.DataFrame({"a": ["x", "x"], "b": ["x", "y"]}), ["a", "b"]) == (["b"], ["a"])

  @pytest.mark.integration
  def test_load_model_dataset_types(test_conn, model_view):   # model_view fixture from Task 1, moved to conftest
      df = load_model_dataset(test_conn)
      assert all(df[c].dtype == "float64" for c in NUMERIC_FEATURES)
      assert not df[CATEGORICAL_FEATURES].isna().any().any()
      assert set(df["is_franchise_dealer"]) <= {"1", "missing"}
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_dataset.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `mining/dataset.py`** to the Interfaces. Move the `model_view` fixture into `tests/conftest.py`.
- [ ] **Step 4: Run the tests and confirm they pass.** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.**

  ```bash
  git add requirements.txt mining/__init__.py mining/dataset.py tests/test_dataset.py tests/conftest.py tests/test_model_view.py
  git commit -m "Add model dataset loader, feature lists and train-only rare-category grouping"
  ```

### Task 3: Splits

**Files:** Create: `mining/splits.py`, `tests/test_splits.py`

**Interfaces:**
- Produces, in `mining.splits`:
  - `@dataclass(frozen=True) Split(name: str, train_idx: np.ndarray, test_idx: np.ndarray, cv: object, groups: np.ndarray | None)`. Here `groups` are the **training-row** groups passed to `cv.split`.
  - `SPLIT_NAMES = ("random", "dealer", "date")`
  - `make_split(df, name: str, seed: int = SEED) -> Split`:
    - `random`: `StratifiedShuffleSplit(1, test_size=0.2)` on the target, then `StratifiedKFold(5, shuffle=True)`.
    - `dealer`: `GroupShuffleSplit(1, test_size=0.2)` on `seller_id`, then `StratifiedGroupKFold(5, shuffle=True)` with groups `seller_id`.
    - `date`: the test set is the last `round(0.2 * n_dates)` distinct `first_seen_date`s (14 of 71), then `StratifiedGroupKFold(5, shuffle=True)` with groups `first_seen_date`.
    - Any other name raises `ValueError`.

- [ ] **Step 1: Write the failing tests.** Use a synthetic frame: 600 rows, 60 sellers, 10 dates, about 10% positive.

  ```python
  def test_random_split_is_stratified_80_20(frame):
      s = make_split(frame, "random"); assert len(s.test_idx) == 120 and abs(frame[TARGET].iloc[s.test_idx].mean() - frame[TARGET].mean()) < 0.02

  def test_dealer_split_never_shares_a_seller(frame):
      s = make_split(frame, "dealer")
      assert not set(frame.seller_id.iloc[s.train_idx]) & set(frame.seller_id.iloc[s.test_idx])
      train = frame.iloc[s.train_idx]
      for a, b in s.cv.split(train, train[TARGET], s.groups):
          assert not set(train.seller_id.iloc[a]) & set(train.seller_id.iloc[b])

  def test_date_split_tests_on_latest_dates(frame):
      s = make_split(frame, "date")
      assert frame.first_seen_date.iloc[s.train_idx].max() < frame.first_seen_date.iloc[s.test_idx].min()
      assert frame.first_seen_date.iloc[s.test_idx].nunique() == 2

  def test_splits_are_deterministic(frame):
      assert (make_split(frame, "dealer").test_idx == make_split(frame, "dealer").test_idx).all()

  def test_unknown_split_name(frame):
      with pytest.raises(ValueError): make_split(frame, "weekly")
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_splits.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `mining/splits.py`.**
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 5 passed.
- [ ] **Step 5: Commit.** `git add mining/splits.py tests/test_splits.py && git commit -m "Add random, dealer-grouped and date splits with matching CV"`

### Task 4: Metrics and threshold tuning

**Files:** Create: `mining/evaluate.py`, `tests/test_evaluate.py`

**Interfaces:**
- Produces, in `mining.evaluate`:
  - `METRIC_KEYS = ["pr_auc", "roc_auc", "precision", "recall", "f1", "accuracy", "threshold", "n", "prevalence", "tn", "fp", "fn", "tp"]`
  - `best_f1_threshold(y_true, scores) -> float`: the score cut-off that maximizes F1, using `precision_recall_curve`; ties go to the higher threshold. Constant scores return `0.5`.
  - `evaluate(y_true, scores, threshold: float) -> dict[str, float]`: has exactly the `METRIC_KEYS`. A row is predicted positive when `score >= threshold`. `roc_auc` and `pr_auc` are NaN when `y_true` has one class. precision, recall and F1 use `zero_division=0`.

- [ ] **Step 1: Write the failing tests:**

  ```python
  def test_perfect_scores():
      m = evaluate([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], 0.5)
      assert m["pr_auc"] == 1.0 and m["f1"] == 1.0 and (m["tn"], m["fp"], m["fn"], m["tp"]) == (2, 0, 0, 2)

  def test_known_confusion():
      m = evaluate([0, 0, 1, 1], [0.6, 0.1, 0.7, 0.2], 0.5)
      assert (m["tn"], m["fp"], m["fn"], m["tp"]) == (1, 1, 1, 1) and m["accuracy"] == 0.5 and m["prevalence"] == 0.5

  def test_best_f1_threshold():
      assert best_f1_threshold([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == 0.35

  def test_single_class_gives_nan_auc():
      m = evaluate([0, 0, 0], [0.1, 0.2, 0.3], 0.5); assert math.isnan(m["roc_auc"]) and math.isnan(m["pr_auc"])

  def test_constant_scores_threshold(): assert best_f1_threshold([0, 1, 0], [0.2, 0.2, 0.2]) == 0.5
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_evaluate.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `mining/evaluate.py`.**
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 5 passed.
- [ ] **Step 5: Commit.** `git add mining/evaluate.py tests/test_evaluate.py && git commit -m "Add PR-AUC-first metrics and out-of-fold F1 threshold"`

### Task 5: Model pipelines, fitting and drivers

**Files:** Create: `mining/models.py`, `tests/test_models.py`

**Interfaces:**
- Consumes: the Task 2 constants and `RareCategoryGrouper`, `Split` (Task 3), `best_f1_threshold` and `evaluate` (Task 4).
- Produces, in `mining.models`:
  - `MODEL_NAMES = ("majority", "price_only_lr", "logistic_regression", "random_forest", "random_forest_no_price")`
  - `RF_GRID = {"clf__max_depth": [10, 20, None], "clf__min_samples_leaf": [5, 20]}` and `RF_TREES = 200`
  - `make_pipeline(name, numeric: list[str], categorical: list[str], n_trees: int = RF_TREES) -> Pipeline`:
    - Every model is a `Pipeline([("prep", ColumnTransformer), ("clf", ...)])`. The ColumnTransformer's parts are named `"num"` and `"cat"`, so the output features read `num__mileage`, `num__missingindicator_price_differential`, `cat__make_B`, and so on.
    - Numerics get `SimpleImputer(strategy="median", add_indicator=True)`. Only the logistic models then add a `StandardScaler`.
    - Categoricals get `RareCategoryGrouper()`, then `OneHotEncoder(handle_unknown="ignore", sparse_output=False)`.
    - Classifiers:
      - `majority`: `DummyClassifier(strategy="prior")`
      - `price_only_lr`: `LogisticRegression(class_weight="balanced", max_iter=2000)` on `["price_differential"]` only
      - `logistic_regression`: the same, on all features
      - `random_forest`: `RandomForestClassifier(n_estimators=n_trees, class_weight="balanced", n_jobs=-1, random_state=SEED)`
      - `random_forest_no_price`: the forest without `price_differential` and `deal_rating_key`
  - `@dataclass ModelResult(model: str, split: str, metrics: dict, best_params: dict, pipeline: Pipeline, features: list[str])`
  - `fit_and_evaluate(df, split: Split, name: str, grid: dict | None = None, n_trees: int = RF_TREES, fixed_params: dict | None = None) -> ModelResult`. The algorithm is fixed:
    1. Features = the spec lists, minus `drop_constant` on the training rows (and minus the name-specific removals).
    2. **The forest only:** `GridSearchCV(pipeline, grid or RF_GRID, scoring="average_precision", cv=split.cv)` is fitted on train with `groups=split.groups`. `random_forest_no_price` skips the search and uses `fixed_params` (the `random_forest` best params of the same split).
    3. The threshold is `best_f1_threshold` on `cross_val_predict(best_pipeline, train, method="predict_proba", cv=split.cv, groups=split.groups)[:, 1]`. For `majority` it is fixed at `0.5`.
    4. Refit on all of train, score test, then `evaluate`.
  - `odds_ratios(result: ModelResult) -> pd.DataFrame` with columns `feature, coefficient, odds_ratio`, sorted by `|coefficient|` descending. It uses `prep.get_feature_names_out()`. Numeric odds ratios are per 1 SD.
  - `permutation_drivers(result, df, split, n_repeats: int = 5) -> pd.DataFrame` with columns `feature, importance_mean, importance_std`: `permutation_importance` on the **raw input columns** of the test rows, with `scoring="average_precision"` and `random_state=SEED`, sorted descending.

- [ ] **Step 1: Write the failing tests.** Use a synthetic frame of 800 rows. The target is about 70% likely when `mileage > 100k` or `make == "B"`, and about 3% otherwise. Add 10% NaN `price_differential`, one constant column `seller_type`, and every other spec column random. Tests pass `grid={"clf__max_depth": [5]}` and `n_trees=30` for speed.

  ```python
  def test_models_beat_majority(frame):
      s = make_split(frame, "random"); base = fit_and_evaluate(frame, s, "majority").metrics
      for name in ("logistic_regression", "random_forest"):
          assert fit_and_evaluate(frame, s, name, grid=FAST, n_trees=30).metrics["pr_auc"] > base["pr_auc"] + 0.2
      assert base["recall"] == 0 and abs(base["pr_auc"] - frame[TARGET].iloc[s.test_idx].mean()) < 1e-9

  def test_constant_feature_dropped(frame):
      r = fit_and_evaluate(frame, make_split(frame, "random"), "logistic_regression"); assert "seller_type" not in r.features

  def test_no_price_model_drops_price_columns(frame): ...  # "price_differential", "deal_rating_key" not in r.features

  def test_threshold_ignores_test_labels(frame):
      s = make_split(frame, "random"); flipped = frame.copy(); flipped.loc[flipped.index[s.test_idx], TARGET] ^= 1
      assert fit_and_evaluate(frame, s, "logistic_regression").metrics["threshold"] == \
             fit_and_evaluate(flipped, s, "logistic_regression").metrics["threshold"]

  def test_unseen_category_at_test_time(frame):   # a make that only appears in test rows must not raise
      ...

  def test_drivers_find_the_signal(frame):
      s = make_split(frame, "random"); r = fit_and_evaluate(frame, s, "random_forest", grid=FAST, n_trees=30)
      assert set(permutation_drivers(r, frame, s).feature.head(2)) == {"mileage", "make"}
      ors = odds_ratios(fit_and_evaluate(frame, s, "logistic_regression")); assert ors.set_index("feature").loc["num__mileage", "odds_ratio"] > 1
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_models.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `mining/models.py`.**
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 6 passed, in under 60 s.
- [ ] **Step 5: Commit.** `git add mining/models.py tests/test_models.py && git commit -m "Add baseline, logistic and random forest pipelines with out-of-fold threshold and drivers"`

### Task 6: EDA statistics, results files and the driver cross-check

**Files:** Create: `mining/eda.py`, `mining/results.py`, `tests/test_eda.py`, `tests/test_results.py`

**Interfaces:**
- Produces, in `mining.eda`:
  - `cohort_drift(df) -> dict`: keys `n_cohorts, min_share, max_share, spearman_rho, p_value, declining`. It uses `scipy.stats.spearmanr` of the daily aged share against the date. `declining = rho < 0 and p < 0.05`.
  - `dealer_concentration(df, min_listings: int = 20) -> dict`: keys `n_dealers, n_dealers_min, share_of_aged_from_top_1pct, median_aged_share_min, max_aged_share_min, n_dealers_min_over_25pct`. "Top 1%" ranks dealers by their aged listing count.
  - `missingness(df, columns) -> pd.DataFrame` with columns `column, null_share` (it counts `"missing"` and NaN).
  - `numeric_medians_by_target(df, numeric) -> pd.DataFrame`: indexed by feature, with columns `median_not_aged, median_aged`.
  - `aged_share_by(df, column, min_count: int = 50) -> pd.DataFrame` with columns `value, n, aged_share`: groups with ≥ `min_count` rows only, sorted by `aged_share` descending. Numeric columns are first cut into quintiles with `pd.qcut(..., duplicates="drop")`.
- Produces, in `mining.results`:
  - `RESULTS_DIR = REPO_ROOT / "results"`
  - `metrics_table(results: list[ModelResult]) -> pd.DataFrame` with columns `model, split, pr_auc, roc_auc, precision, recall, f1, accuracy, threshold, n, prevalence, best_params` (`best_params` as JSON text)
  - `confusion_table(results) -> pd.DataFrame` with columns `model, split, tn, fp, fn, tp`
  - `drivers_table(rows: list[tuple[str, str, str, pd.DataFrame]]) -> pd.DataFrame`: the input is `(model, split, method, frame)`, and the output columns are `model, split, method, feature, value, std`. `method` is `"odds_ratio"` or `"permutation"`.
  - `crosscheck(df, permutation: pd.DataFrame, top_n: int = 5) -> pd.DataFrame` with columns `feature, importance, low_value, low_share, high_value, high_share, spread`, built from `aged_share_by`. It is the spec §8 check that drivers agree with the aggregates.
  - `write_results(tables: dict[str, pd.DataFrame], results_dir: Path = RESULTS_DIR) -> list[Path]`: writes `<key>.csv` for each table and returns the paths.

- [ ] **Step 1: Write the failing tests:**
  - `test_cohort_drift_detects_decline`: 20 dates, share falling 0.20 → 0.01, so `declining` is True.
  - `test_cohort_drift_flat`: alternating shares, so `declining` is False.
  - `test_dealer_concentration`: dealer A has 30 listings (15 aged), plus 100 single-listing dealers (none aged), so `share_of_aged_from_top_1pct == 1.0`, `n_dealers_min == 1` and `max_aged_share_min == 0.5`.
  - `test_aged_share_by_filters_small_groups`
  - `test_missingness_counts_missing_label`
  - `test_metrics_table_shape`: 2 fake `ModelResult`s give 2 rows with the exact columns.
  - `test_crosscheck_spread`: on a categorical with known shares, `spread == high_share - low_share`.
  - `test_write_results_round_trip`: uses `tmp_path`.
- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_eda.py tests/test_results.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `mining/eda.py` and `mining/results.py`.**
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 8 passed.
- [ ] **Step 5: Commit.** `git add mining/eda.py mining/results.py tests/test_eda.py tests/test_results.py && git commit -m "Add EDA statistics, results tables and driver cross-check"`

### Task 7: EDA notebook

**Files:** Create: `notebooks/01_eda.ipynb`, `results/figures/*.png`, `results/eda_summary.csv`

- [ ] **Step 1: Write the notebook.** It calls only `mining.*` and reads `v_model_dataset` plus the OLAP views. Sections, in order (one markdown heading each):
  1. **Load:** row count and NULL-target count.
  2. **Target:** aged share and the days-on-market median, with a histogram on a log x-axis → `results/figures/dom_hist.png`.
  3. **What days-on-market measures:** the share of rows with DOM ≥ observed days, and with `days_at_dealer` ≥ DOM, read from `v_listing_flat`. This justifies the never-features.
  4. **Censoring check:** `cohort_drift`, plus a plot of the daily aged share from `v_cohort_drift` → `cohort_drift.png`. The text states the decision: the date split runs regardless, as a robustness check, because daily shares swing from 0.025 to 0.278.
  5. **Dealer checks:** `dealer_concentration`, plus the top 10 of `v_slow_dealers` by `aged_rank`.
  6. **Feature profiles:**
     - `aged_share_by` for every categorical feature and for `age_band`, `mileage_band` and `price_diff_band`
     - `numeric_medians_by_target`
     - one bar chart per band → `aged_by_<band>.png`
  7. **Price position:** the bands, with the reverse-causality caveat from Global Constraints.
  8. **Missingness:** `missingness`, with the "flagged / not flagged" note.

  The last cell writes `results/eda_summary.csv` (key, value) with the headline numbers from sections 1–5.
- [ ] **Step 2: Execute it.** Run `.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebooks/01_eda.ipynb` with the sandbox disabled. Expected:
  - exit 0
  - 66,103 rows, 0 dropped, aged share 0.0856, 19,614 dealers, 257 with ≥ 20 listings
  - the figures exist
- [ ] **Step 3: Read every output, then write the narrative markdown cells.** Use the printed numbers only. Re-execute.
- [ ] **Step 4: Commit.** `git add notebooks/01_eda.ipynb results/eda_summary.csv results/figures/ && git commit -m "Add EDA notebook: censoring, dealer concentration, feature profiles"`

### Task 8: Models notebook and results CSVs

**Files:** Create: `notebooks/02_models.ipynb`, `results/model_metrics.csv`, `results/confusion_matrices.csv`, `results/drivers.csv`, `results/crosscheck.csv`

- [ ] **Step 1: Write the notebook.**
  1. Load the data with `drop_null_target`, and print the drop count.
  2. For each split in `SPLIT_NAMES` and each model in `MODEL_NAMES`, call `fit_and_evaluate`. `random_forest_no_price` gets `fixed_params` from that split's `random_forest`.
  3. Show the metrics pivot (model × split, PR-AUC first) and the confusion matrices.
  4. Collect:
     - `odds_ratios` (the top 15) for `logistic_regression` on the `random` and `dealer` splits
     - `permutation_drivers` for `random_forest` on the `random` and `dealer` splits
  5. Run `crosscheck` on the `random`-split random-forest drivers.
  6. Write all four tables with `write_results` → `model_metrics`, `confusion_matrices`, `drivers`, `crosscheck`. Then plot the PR curves for the `dealer` split → `results/figures/pr_curves_dealer.png`.
- [ ] **Step 2: Execute it in the background.** It takes about 20–40 min on the M1, mostly the forest grid (6 × 5 folds × 3 splits). Run `.venv/bin/jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=7200 notebooks/02_models.ipynb` with the sandbox disabled. Expected:
  - exit 0
  - `model_metrics.csv` has 15 rows (5 models × 3 splits)
  - the majority PR-AUC equals each test set's prevalence (≈ 0.086)
  - `drivers.csv` and `crosscheck.csv` are non-empty
- [ ] **Step 3: Read the results, then write the narrative cells.** Cover:
  - each model against both baselines
  - the random → dealer → date gap, and what it says about dealer leakage and cohort shift
  - the top drivers, and whether the cross-check agrees
  - the price-position caveat
  - the effect of dropping price (`random_forest_no_price`)

  Re-execute.
- [ ] **Step 4: Run the whole suite.** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit.** `git add notebooks/02_models.ipynb results/model_metrics.csv results/confusion_matrices.csv results/drivers.csv results/crosscheck.csv results/figures/pr_curves_dealer.png && git commit -m "Add models notebook: baselines, logistic regression, random forest on three splits"`

## Decisions this plan makes beyond the spec

- **The date split always runs.** Spec §8 makes it conditional on a declining cohort trend, but daily aged shares swing from 0.025 to 0.278 with no monotone trend. A cohort shift is plausible either way, and the run is cheap.
- **The under-50 rule applies to every categorical**, not just make and state, because `transmission` has 38 values.
- **Constant features are dropped automatically.** `seller_type` is always `DEALER`.
- **Added `random_forest_no_price` as an ablation**, because price position may partly result from aging.
- **The model view includes NULL-target rows**, so the drop count is reported in pandas, per spec §8.
- **`age_band` and the slow-dealer rank are added now.** Spec §7 lists both, and Plan 1 left them out.
