# CarGurus Inventory-Aging Warehouse — Design Spec

- **Course:** CS 7050 Data Warehousing and Data Mining (KSU, Section W01)
- **Author:** Nicholas Haswell
- **Spec date:** 2026-11-07
- **Final submission:** 2026-12-06
- **Source proposal:** `CS_DW_DataWarehousing/CS7050_Project_Proposal_Nicholas_Haswell.pdf`

## 1. Goal

Identify which factors are associated with longer inventory aging for used vehicles. The candidate factors are model year, mileage, vehicle type, fuel type, location, dealer characteristics and relative price position. A listing counts as aged when `daysOnMarket > 30`.

The project delivers:

1. A MySQL star-schema warehouse.
2. A reproducible Python ETL with source-to-target reconciliation.
3. SQL/OLAP views covering roll-up, drill-down, slice and dice.
4. Classification models: logistic regression and random forest, evaluated against baselines.
5. A Tableau dashboard.
6. *(Optional)* A text-to-SQL LLM component evaluated by execution accuracy against the warehouse.
7. A written report.

**Out of scope** (as in the proposal): time-series forecasting, clustering, association rules, cross-day listing tracking, and any use of `[PREMIUM]`-masked fields.

## 2. Data findings that shape the design

These were measured on 2026-11-03/07 against the local files.

| Finding | Consequence |
|---|---|
| 3 export folders and 90 CSVs cover **71 unique dates** (2026-08-11 → 2026-10-20). The 19 overlapping dates are **byte-identical**. | Load one canonical copy per date. If copies ever differ, stop for review. |
| **66,103 rows**, every `listingId` unique, **no listing on more than one date**. | Analysis is cross-sectional, and `listing_id` is traceability only. The proposal's "15,103 rows / 20 files" figure is superseded. |
| Every row's `_firstSeenAt` date equals its file date. `_lastSeenAt` is later. | Each file is a **first-seen cohort**, not a daily snapshot. The fact date is named `first_seen_date`. |
| Target prevalence is **8.6%** (`daysOnMarket` median 7). | The majority-class baseline is about 91.4% accurate, so PR-AUC, recall and F1 lead. Models use class weighting. |
| 18,823 dealers, median 2 rows each. Among the 227 dealers with ≥ 20 rows, the aged share has median 2% and max 67%, and 10 dealers exceed 25%. | Aging is concentrated in a small set of slow dealers. Evaluation needs a dealer-grouped split, and the OLAP views show dealer concentration. |
| The CSVs are **iCloud "dataless" placeholders** (`compressed,dataless`). Six October files timed out on read. | The ETL must materialize and verify files before loading, and never load a partial set. |
| Premium fields (`price`, `expectedPrice`, `dealScore`, `vin`, lat/long, seller name/contact, images) are masked as `[PREMIUM]`. | Excluded. The masked value is never converted to 0. |

## 3. Environments

| Where | What runs there |
|---|---|
| **Mac (local)** | MySQL 8 (Homebrew), Python venv, ETL, OLAP SQL, EDA and modeling notebooks, CSV/SQLite exports. Tableau Public. |
| **NRP JupyterHub** (`cs7050-ksu.nrp-nautilus.io`, GPU — 1x standard = Tesla V100 32 GB, Python 3.11, torch 2.14 cu126, transformers 5.17) | The optional LLM component only. NRP cannot reach local MySQL, so it reads an uploaded SQLite copy of the warehouse. |

- MySQL credentials come from environment variables (or a git-ignored `.env`) and are never committed.
- NRP constraints:
  - The home folder has about 9 GB free, so 7B weights are cached on the ephemeral `/tmp` disk (562 GB free) via `HF_HOME`.
  - fp16 only, because the V100 has no bf16.
  - Servers auto-stop after 1 hour idle.

## 4. Repository layout

```
DW-and-DM-Project/
├── .gitignore              # raw data, data/raw/, .venv, .env, *.sqlite, .DS_Store
├── README.md               # how to reproduce end to end
├── requirements.txt        # Mac-side Python deps (pinned)
├── CS_DW_DataWarehousing/  # existing inputs: proposal, Phase 1/2 artifacts (tracked);
│                           #   carguruscom-dataset-main*/ raw exports (git-ignored)
├── data/raw/               # materialized canonical CSVs + MANIFEST.csv (git-ignored)
├── sql/
│   ├── 01_schema.sql       # revised star schema (supersedes Phase 2 draft)
│   ├── 02_views_olap.sql   # OLAP + dealer-concentration + cohort views
│   └── 03_view_model.sql   # v_model_dataset
├── etl/
│   ├── materialize.py      # pick canonical file per date, force-download, verify, copy
│   ├── loader.py           # refactor of Phase 2 load_one_csv.py
│   ├── batch.py            # load every file in MANIFEST, stop on first failure
│   ├── reconcile.py        # post-load verification report
│   ├── export_extracts.py  # OLAP views → dashboard/extracts/*.csv
│   └── export_sqlite.py    # warehouse → cargurus_dw.sqlite for NRP
├── tests/                  # pytest: parsing rules, target rule, file selection, loader integration
├── notebooks/              # 01_eda, 02_models, (03_text2sql runs on NRP)
├── llm/                    # questions.jsonl, text2sql_eval.py, results/
├── dashboard/              # extracts/, workbook, screenshots
└── docs/                   # specs, plans, report drafts
```

The Phase 2 files in `CS_DW_DataWarehousing/` stay as historical artifacts, and new work goes in the folders above.

## 5. Warehouse schema (`sql/01_schema.sql`)

The starting point is the Phase 2 draft, with the changes below. The grain is **one row per listing, in the cohort of the date it was first seen**.

**Fact `fact_listing`** (renamed from `fact_listing_snapshot`)
- Rename `snapshot_date_key` → `first_seen_date_key`. The FK to `dim_date` is unchanged.
- **Add** these columns:
  - `deal_rating_key VARCHAR(20)`: a degenerate dimension (GREAT_PRICE … OUTLIER, NA), listed in the proposal but missing from the draft.
  - `first_seen_at DATETIME`, `last_seen_at DATETIME`: used for the censoring analysis.
  - `images_count SMALLINT`, `options_count SMALLINT`: merchandising signals.
- **Keep** these columns:
  - `mileage`, `days_on_market`, `days_at_dealer`, `price_differential`, `accident_count`, `owner_count`, `has_vehicle_history_report`
  - `high_inventory_age`, set to NULL when `days_on_market` is NULL, 1 when > 30, else 0
  - the lineage columns `source_file_id`, `source_row_number`, `listing_id`
- Add a unique key on `listing_id`, enforced because listing IDs are unique across the whole data set.

**`dim_vehicle`.** The grain changes to **vehicle configuration**: year, make, model, trim, body style, fuel type, drivetrain, transmission, engine and condition. The natural key is the profile hash, and `source_car_id` is dropped. If the dimension were keyed by `carId`, it would risk becoming one row per listing, which is not a dimension.

**`dim_dealer`.** Unchanged: `seller_id` + profile hash, so a dealer whose rating or review count changes gets a new version row.

**`dim_location`.** Unchanged, plus a derived `census_region`, filled from a static state → region map in the ETL. This creates the hierarchy **city → state → region → country** for roll-ups. Latitude and longitude stay NULL because they are premium-masked.

**`dim_date`.** Unchanged. Its hierarchy is day → week → month → quarter.

**`etl_source_file`.** Unchanged. It records lineage, SHA-256, row counts and load status.

## 6. ETL

**Flow:** `materialize.py` → `data/raw/` + `MANIFEST.csv` → `batch.py` → `loader.py` → MySQL → `reconcile.py`

### `materialize.py`
- Scans the three export folders and groups CSVs by date.
- Reads each candidate file in full, which forces the iCloud download, retrying with backoff on timeout.
- Hashes each file. Copies sharing a date must have equal hashes; if they differ, the script exits with an error naming the date.
- Copies one canonical file per date to `data/raw/YYYY-MM-DD.csv`.
- Writes `MANIFEST.csv`: date, chosen source folder, SHA-256, row count.
- **Exits non-zero if any date cannot be read**, so a partial manifest is never produced.

### `loader.py`
This is the Phase 2 `load_one_csv.py` logic, kept and refactored into importable functions. It keeps:
- the transactional per-file load and rollback
- SHA-256 duplicate-file skip
- the same-date revision guard
- dimension caches
- `[PREMIUM]` → NULL

It adds the new columns, the configuration-grain vehicle key, and the census-region derivation.

### `batch.py`
- Loads every manifest entry in date order and stops at the first failure.
- Re-running is idempotent, because files that are already loaded are skipped by hash.

### `reconcile.py`
Writes `docs/reconciliation_report.md` and exits non-zero if any check fails:
- Every manifest file (71 expected) is in `etl_source_file` as `LOADED`, with `source_row_count = loaded_row_count`.
- Total fact rows equal the manifest row total (expected 66,103).
- Zero duplicate `listing_id`s.
- Zero orphaned foreign keys in each dimension.
- A null-rate table per fact and dimension column (reported, not failed).
- The target distribution (reported). The expected aged share is about 8.6%.

## 7. OLAP views (`sql/02_views_olap.sql`)

All aggregates report `n_listings`, `n_dealers` (distinct) and `top_dealer_share`, so a pattern driven by one dealer is visible. Averages and shares are computed in SQL. Medians are computed in the notebooks, because MySQL has no median aggregate.

- `v_listing_flat`: the fact joined to every dimension, with derived `vehicle_age`, `mileage_band` and `age_band`.
- **Roll-up:** aging by state → census region → national, using `WITH ROLLUP`.
- **Drill-down:** make → model → trim.
- **Slice:** for example, electric vehicles only, and CPO only.
- **Dice:** body style × mileage band × region.
- **Price position:** deal rating and price-differential band × aging.
- **Dealer concentration:** per segment, plus a slow-dealer list (dealers with ≥ 20 listings ranked by aged share).
- **Cohort drift:** aged share by `first_seen_date`, used for the censoring check.

## 8. Modeling (`notebooks/02_models.ipynb`)

**Input.** `v_model_dataset` (`sql/03_view_model.sql`), read from MySQL with pandas.

**Target.** `high_inventory_age`. Rows with a NULL target are dropped and counted.

**Features.**
- Numeric: vehicle age, mileage, accident count, owner count, seller rating, seller review count, price differential, images count, options count.
- Categorical: make, body style, fuel type, drivetrain, transmission, condition, history-report flag, seller type, franchise flag, state, deal rating.
- Make and state values with fewer than 50 rows are grouped as "Other".

**Excluded by design.**
- `days_on_market` defines the target.
- `days_at_dealer` would leak the target.
- `listing_id`, `seller_id` and all surrogate keys are identifiers, not features.
- Premium fields are masked.

**Models.**
- Majority-class baseline.
- Price-differential-only logistic regression baseline.
- **Logistic regression:** one-hot encoding, standard scaling, `class_weight='balanced'`. Read through odds ratios.
- **Random forest:** `class_weight='balanced'`, small grid search over depth and min-leaf. Read through permutation importance.

**Evaluation.**
- **Primary metric:** PR-AUC.
- **Also reported:** ROC-AUC, precision, recall, F1 at a validation-tuned threshold, confusion matrix, and accuracy shown next to the majority baseline.
- **Splits:**
  - (a) 80/20 stratified holdout, with stratified 5-fold CV on the training portion.
  - (b) A **dealer-grouped** split (`GroupShuffleSplit` / `GroupKFold` on `seller_id`).

  Both are reported, and the gap between them is discussed.
- **Censoring check:** if the cohort-drift view shows the aged share falling for late cohorts, add a date-based split as a robustness check and document the limitation.
- **Cross-check:** compare the top model drivers with the OLAP aggregates, and report any disagreement.

## 9. Dashboard (`dashboard/`)

- **Tool:** Tableau Public on the Mac, reading CSV extracts written by `export_extracts.py`. No live database connection is needed.
- **Saving:** the workbook is saved locally. If it is ever published, it carries the Rebrowser attribution required by the dataset license.
- **Pages:**
  1. Aging overview.
  2. Pricing position.
  3. Geography.
  4. Dealer concentration.
  5. Model results: drivers and confusion matrix, from a small CSV the modeling notebook writes.

## 10. Optional LLM component: text-to-SQL over the warehouse

**Gate.** Go/no-go on **2026-11-21**. It starts only if the models (section 8) are done. If cut, the report says so.

**Question set.** `llm/questions.jsonl` holds about 40 plain-English questions about the warehouse.
- Each has a hand-checked **gold SQL** query and a difficulty bucket: single table, one join, multi-join, or aggregation with grouping.
- Gold SQL uses a portable subset that runs on both MySQL and SQLite.
- Each gold query is validated by running it on both engines and confirming identical results.
- The gold queries double as documented OLAP examples in the report.

**Database on NRP.** `export_sqlite.py` writes `cargurus_dw.sqlite`, which is uploaded to NRP `~/project/`.

**Conditions.** Each question is run with greedy decoding under three prompt conditions:
1. Zero-shot with the schema DDL.
2. Few-shot with 3 examples from a separate example pool, never from the test questions.
3. Few-shot plus the data dictionary (column meanings and enumerated values).

**Models.**
- `Qwen/Qwen2.5-Coder-1.5B-Instruct`, the course base model, already cached.
- A 7B coder instruct model in fp16, for example `Qwen/Qwen2.5-Coder-7B-Instruct`, cached on `/tmp`. The final pick is confirmed in the plan.
- *Stretch:* evaluate the course LoRA adapter (`02_lora_finetune.py`, trained on `sql-create-context`) on these questions, as a transfer test.

**Metrics.**
- **Execution accuracy:** result sets are compared order-insensitively unless the question requires an order, with numeric tolerance 1e-6.
- Valid-SQL rate.
- Accuracy per difficulty bucket.
- A hand-labeled error taxonomy of failures: wrong table, wrong join, wrong aggregate, wrong filter, syntax.
- Consistency: 3 sampled runs (temperature 0.7) on the best configuration.

**Course rules.**
- Every NRP run is wrapped in the course's `record_run(...)`. Its signature is confirmed on NRP during planning.
  - *Update 2026-12-06:* the course's `common.py` on NRP has no `record_run`, so the run is recorded in `llm/results/run_info.json` instead. The run was assigned an NVIDIA TITAN Xp (12 GB), not a V100; fp16 works on it.
- The course's `common.py` metric is not modified. Our metric lives in `llm/text2sql_eval.py`.

## 11. Testing and verification

- **Unit tests (pytest, written test-first):**
  - value cleaning (`clean`, `as_int`, `as_decimal`, `as_bool`, `[PREMIUM]` → NULL)
  - the target rule, including the NULL and boundary cases 30 and 31
  - canonical-file selection and the hash-mismatch failure
  - census-region mapping
  - result-set comparison for the text-to-SQL metric
- **Integration test:** load two real CSVs into a throwaway `cargurus_dw_test` database, run `reconcile.py` against it, then drop it.
- **Full verification:** a clean rebuild from an empty database runs `materialize` → `batch` → `reconcile`. Every check passes, and the run is repeated once more in week 4 to prove reproducibility.

## 12. Timeline

| Week | Dates | Exit criterion |
|---|---|---|
| 1 | Nov 7–13 | MySQL installed. Files materialized (71/71). Schema built. All files loaded. `reconcile.py` passes. OLAP views created. |
| 2 | Nov 14–20 | EDA (censoring and dealer checks) done. Both models evaluated on both splits. Results CSVs written. |
| 3 | Nov 21–27 | LLM go/no-go on the 21st. Dashboard built. LLM runs complete if go. Thanksgiving week is light. |
| 4 | Nov 28–Dec 5 | Clean-rebuild verification. Report written. Buffer. **Submit by Dec 6.** |

## 13. Roles

- **Claude:** writes the schema, ETL, tests, views, notebooks, LLM harness, extracts, and report drafts, and verifies each step.
- **Nicholas:** runs anything needing his credentials or apps (MySQL password, Tableau, NRP sessions, D2L submission), reviews results, and owns the final report.

## 14. Risks

| Risk | Mitigation |
|---|---|
| iCloud evicts the raw files again | Materialize once into `data/raw/` with a verified manifest. The batch loader refuses a partial manifest. Optionally move the repo out of `~/Documents`. |
| Right-censoring in late cohorts | Cohort-drift view, date-split robustness check, documented limitation. |
| Dealer leakage inflates scores | Dealer-grouped split reported next to the random split. |
| Class imbalance hides poor recall | PR-AUC first, class weighting, tuned threshold, baselines. |
| MySQL/SQLite dialect drift breaks gold SQL | Portable subset, gold SQL validated on both engines. |
| NRP busy or idle stop kills a run | Smoke-test first. Runs sized to finish within an hour. Weights re-download to `/tmp` each session. |
| Schedule slip | The LLM is cut at the Nov 21 gate, and week 4 is kept as buffer. |
| Bare `python3` on the Mac still resolves to micromamba 3.9 | Create the project venv explicitly with `/usr/local/bin/python3.15` (3.15.2). Prebuilt arm64 wheels for 3.15 were confirmed on 2026-11-07 for pandas, numpy, scipy, scikit-learn, matplotlib, pytest and mysql-connector-python. The resolver picked JupyterLab 3.5.x, so whether notebooks run in JupyterLab 3.5 or VS Code is decided in the plan. |
