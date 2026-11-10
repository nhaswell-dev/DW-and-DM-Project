# Plan 3: Dashboard Extracts and Tableau Dashboard — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce the spec §9 dashboard. `etl/export_extracts.py` writes Tableau-ready CSVs from the warehouse and the Plan 2 results. A page-by-page build guide lets Nicholas build the five-page Tableau Public workbook. Claude then checks the finished pages against the known numbers.

**Architecture:**
- **Extracts.** One flat listings extract carries the per-listing pages (overview, pricing, geography), and Tableau does the aggregation there. Logic SQL already does well comes from small view extracts:
  - `top_dealer_share`
  - the slow-dealer rank
  - the observed-days drift
- **Model results.** These come from `results/*.csv`, reshaped for Tableau.
- **Every extract** uses human-readable labels plus numeric sort keys, so Tableau never sorts bands alphabetically or shows NULL as "None".
- **The workbook.** Nicholas builds it in the Tableau GUI (spec §13: he runs the apps) from `dashboard/BUILD_GUIDE.md`.

**Tech Stack:** Python 3.15 venv, `mysql-connector-python`, pandas 3.1.1, and Tableau Public 2026.3.0 (installed at `/Applications/Tableau Public (Apple silicon).app`, signed by Tableau Software).

**Spec:** `docs/superpowers/specs/2026-11-07-cargurus-dw-design.md` (sections 4, 9, 12, 13)

**Later plans:** Plan 4, the text-to-SQL LLM (go/no-go 2026-11-21).

## Global Constraints

- **Python:** always `.venv/bin/python`. Read `cargurus_dw` through `etl.db.connect()`, and tests use `cargurus_dw_test` (the `model_view` fixture). Never print connection parameters.
- **Output folder:** `dashboard/extracts/`, UTF-8 CSV with a header row and no index. Dates are ISO `YYYY-MM-DD`. Shares are fractions from 0 to 1 (Tableau formats them as percent). A NULL is an **empty cell**, never `None`, `nan` or `NULL`.
- **Labels:**
  - `aged_label`: `"Aged (>30 days)"` / `"Not aged"`
  - `franchise_label`: `"Franchise"` / `"Not flagged"`
  - `history_report_label`: `"Has history report"` / `"Not flagged"`
  - NULL target → empty
- **Sort keys:**
  - `age_band_order`: `0-2`=1, `3-5`=2, `6-10`=3, `11-15`=4, `16+`=5
  - `mileage_band_order`: `0-25k`=1, `25-50k`=2, `50-75k`=3, `75-100k`=4, `100-150k`=5, `150k+`=6
  - `price_band_order`: `below_market_2k+`=1, `below_market_0-2k`=2, `above_market_0-2k`=3, `above_market_2k+`=4
  - A NULL band → empty order.
- **Price sign:** a positive `price_differential` means priced **below** market. Every pricing page caption says so.
- **Attribution (dataset license):** every dashboard page footer reads "Data: CarGurus.com US Vehicle Listings Dataset, Rebrowser (2026), free research sample. Not affiliated with CarGurus." It is required if the workbook is ever published.
- **No masked or contact fields** in any extract: `seller_name`, latitude, longitude, street, phone, website, VIN or price.
- **Reference numbers** the finished dashboard must show (from `docs/findings_qa.md`):
  - national aged share 8.56% of 66,103 listings
  - Midwest 9.15%, West 7.44%
  - CPO 24.2% vs used 7.6%
  - GREAT_PRICE 16.5%
  - random-forest PR-AUC 0.423 / 0.375 / 0.466 on the random / dealer / date splits
- **Git:** work on branch `plan3-dashboard`, cut from `master`. Stage only named files; commit messages carry no attribution lines. All extracts are committed (graders can open the workbook without MySQL) if `listings.csv` ≤ 15 MB. If it's larger, ignore it and rely on the packaged `.twbx`.
- **SQL in Python:** extract queries are constants in `etl/export_extracts.py`. They select from the views only, never from the base tables.

## Review Focus

1. **NULL rendered as text.** pandas or the `csv` module writes `None`/`nan`, and Tableau then shows a bogus "None" category. Tested in Task 1 (`test_nulls_are_empty_cells`).
2. **Bands sorted alphabetically.** `100-150k` would land before `25-50k`, and `above_market…` before `below_market…`. The sort keys prevent it. Tested in Task 1 (`test_label_row_labels_and_orders`).
3. **Stale extracts after a warehouse rebuild.** The listings extract and the warehouse must agree, so the export writes `extracts_manifest.csv` with row counts and the run time. Tested in Task 1 (`test_manifest_row_counts_match_files`).
4. **Shares as percentages vs fractions.** A share of `8.56` instead of `0.0856` breaks Tableau's percent format. Tested in Task 1 (`test_share_columns_are_fractions`).
5. **The confusion matrix in the wrong shape.** Tableau needs long format (actual × predicted). A wide `tn,fp,fn,tp` row cannot become a heatmap. Tested in Task 2 (`test_confusion_long`).

---

### Task 1: Warehouse extracts

**Files:**
- Create: `etl/export_extracts.py`, `tests/test_export_extracts.py`

**Interfaces:**
- Consumes: `etl.db.connect`, `REPO_ROOT`, and the views from Plans 1–2: `v_listing_flat`, `v_cohort_drift`, `v_aging_by_segment`, `v_aging_by_price_position`, `v_slow_dealers`.
- Produces, in `etl.export_extracts`:
  - `EXTRACT_DIR = REPO_ROOT / "dashboard" / "extracts"`
  - `LISTING_COLUMNS: list[str]`, exactly:
    `listing_id, first_seen_date, census_region, seller_state, seller_id, make, model, body_style, fuel_type, drivetrain, vehicle_condition, model_year, vehicle_age, age_band, age_band_order, mileage, mileage_band, mileage_band_order, price_differential, price_diff_band, price_band_order, deal_rating_key, franchise_label, history_report_label, days_on_market, high_inventory_age, aged_label`
  - `VIEW_EXTRACTS: dict[str, str]`, mapping the file stem to SQL:
    - `cohort_drift` ← `v_cohort_drift`
    - `segment_concentration` ← `v_aging_by_segment`
    - `price_position` ← `v_aging_by_price_position`, plus `price_band_order`
    - `slow_dealers` ← `v_slow_dealers`, ordered by `aged_rank`
  - `label_row(row: dict) -> dict`: adds the three labels and three order keys to a `v_listing_flat` row. It is pure, with no database.
  - `export_warehouse(conn, out_dir: Path = EXTRACT_DIR) -> dict[str, int]`: writes `listings.csv` and each `VIEW_EXTRACTS` file, and returns the row count per stem.
  - `write_manifest(counts: dict[str, int], out_dir: Path) -> Path`: writes `extracts_manifest.csv` with columns `extract, rows, exported_at`.

- [ ] **Step 1: Create the branch.** Run `git checkout -b plan3-dashboard master`.
- [ ] **Step 2: Write the failing tests:**

  ```python
  def test_label_row_labels_and_orders():
      r = label_row({"high_inventory_age": 1, "is_franchise_dealer": None, "has_vehicle_history_report": 1,
                     "age_band": "16+", "mileage_band": "100-150k", "price_diff_band": "below_market_2k+"})
      assert (r["aged_label"], r["franchise_label"], r["history_report_label"]) == ("Aged (>30 days)", "Not flagged", "Has history report")
      assert (r["age_band_order"], r["mileage_band_order"], r["price_band_order"]) == (5, 5, 1)
      assert label_row({"high_inventory_age": None, "age_band": None, "mileage_band": None, "price_diff_band": None,
                        "is_franchise_dealer": 1, "has_vehicle_history_report": None})["aged_label"] is None

  @pytest.mark.integration   # the model_view fixture: two_file_raw loaded plus views
  def test_listings_extract(test_conn, model_view, tmp_path):
      counts = export_warehouse(test_conn, tmp_path)
      header, rows = read_csv(tmp_path / "listings.csv")   # helper in the test module
      assert header == LISTING_COLUMNS and counts["listings"] == len(rows) == 4
      assert set(counts) == {"listings", *VIEW_EXTRACTS}

  def test_nulls_are_empty_cells(test_conn, model_view, tmp_path):
      export_warehouse(test_conn, tmp_path)
      for f in tmp_path.glob("*.csv"):
          assert not {"None", "nan", "NaN", "NULL"} & {cell for row in read_csv(f)[1] for cell in row}

  def test_share_columns_are_fractions(test_conn, model_view, tmp_path): ...   # every share_* cell parses to 0 <= x <= 1
  def test_no_masked_columns(test_conn, model_view, tmp_path): ...             # no header contains seller_name/latitude/longitude/street/phone/website/vin
  def test_manifest_row_counts_match_files(test_conn, model_view, tmp_path): ...  # manifest rows == data rows per file
  ```

- [ ] **Step 3: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_export_extracts.py -v`. Expected: an ImportError.
- [ ] **Step 4: Implement.** Write rows with `csv.writer` after mapping `None` → `""`, `Decimal` → `float` and `date` → `isoformat()`.
- [ ] **Step 5: Run the tests and confirm they pass.** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 6: Commit.** `git add etl/export_extracts.py tests/test_export_extracts.py && git commit -m "Add Tableau extracts from the warehouse views"`

### Task 2: Model-results extracts

**Files:**
- Modify: `etl/export_extracts.py`, `tests/test_export_extracts.py`

**Interfaces:**
- Consumes: `results/model_metrics.csv`, `results/confusion_matrices.csv`, `results/drivers.csv` (Plan 2 `mining.results` schemas).
- Produces:
  - `MODEL_LABELS = {"majority": "Majority baseline", "price_only_lr": "Price-only logistic", "logistic_regression": "Logistic regression", "random_forest": "Random forest", "random_forest_no_price": "Random forest (no price)"}`
  - `SPLIT_LABELS = {"random": "Random 80/20", "dealer": "Unseen dealers", "date": "Later dates (Oct 7–20)"}`
  - `confusion_long(confusion: pd.DataFrame) -> pd.DataFrame` with columns `model, model_label, split, split_label, actual, predicted, count, share_of_actual`. It has 4 rows per (model, split). `actual` and `predicted` are `"Aged"` / `"Not aged"`.
  - `drivers_top(drivers: pd.DataFrame, top_n: int = 15) -> pd.DataFrame`: the `top_n` rows per (model, split, method), by `value` descending for permutation and by `|log(value)|` descending for odds ratios. It adds `model_label`, `split_label` and `rank`.
  - `export_results(results_dir: Path, out_dir: Path) -> dict[str, int]`: writes `model_metrics.csv` (adding `model_label` and `split_label`), `confusion_long.csv` and `drivers_top.csv`.

- [ ] **Step 1: Write the failing tests:**

  ```python
  def test_confusion_long():
      wide = pd.DataFrame([{"model": "random_forest", "split": "dealer", "tn": 90, "fp": 10, "fn": 4, "tp": 6}])
      long = confusion_long(wide).set_index(["actual", "predicted"])
      assert len(long) == 4 and long.loc[("Aged", "Aged"), "count"] == 6
      assert long.loc[("Aged", "Aged"), "share_of_actual"] == 0.6 and long.loc[("Not aged", "Aged"), "share_of_actual"] == 0.1
      assert set(long.model_label) == {"Random forest"} and set(long.split_label) == {"Unseen dealers"}

  def test_drivers_top_ranks_each_group(): ...      # 20 permutation rows -> 15 kept, rank 1 = largest value
  def test_odds_ratios_ranked_by_distance_from_one(): ...   # OR 0.2 outranks OR 1.5
  def test_export_results_writes_three_files(tmp_path): ...  # uses the real results/ dir, read-only
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_export_extracts.py -v`. Expected: the new tests fail on ImportError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests and confirm they pass.** Expected: all pass.
- [ ] **Step 5: Commit.** `git add etl/export_extracts.py tests/test_export_extracts.py && git commit -m "Add model-results extracts for the dashboard"`

### Task 3: CLI, real export, README

**Files:**
- Modify: `etl/export_extracts.py` (`main`), `README.md` (a dashboard section)
- Create: `dashboard/extracts/*.csv`

**Interfaces:**
- Produces: the CLI `python -m etl.export_extracts [--out dashboard/extracts] [--results results] [--database cargurus_dw]`. It runs `export_warehouse`, `export_results` and `write_manifest`, then prints one `stem: rows` line per extract. It exits 1 on error, and 1 when the `listings` count differs from `SELECT COUNT(*) FROM fact_listing`.

- [ ] **Step 1: Write the failing test.** `test_cli_runs_against_test_database` (integration) calls `main(["--out", tmp, "--database", "cargurus_dw_test"])` on the `model_view` fixture and expects 0 plus the files written.
- [ ] **Step 2: Run the test and confirm it fails.** Implement `main`, then run the test and confirm it passes.
- [ ] **Step 3: Run it on the real data.** Run `.venv/bin/python -m etl.export_extracts`. Expected:
  - `listings: 66103`
  - `cohort_drift: 71`
  - `slow_dealers: 257`
  - `model_metrics: 15`
  - `confusion_long: 60`
  - `price_position` and `segment_concentration` non-zero

  Then check `ls -la dashboard/extracts/`: is `listings.csv` ≤ 15 MB?
- [ ] **Step 4: Update the README.** Add a "Dashboard" section with the export command and a pointer to `dashboard/BUILD_GUIDE.md`.
- [ ] **Step 5: Commit.** `git add etl/export_extracts.py tests/test_export_extracts.py README.md dashboard/extracts/ && git commit -m "Export dashboard extracts from the real warehouse"`

### Task 4: Build guide, then the workbook (Nicholas), then verification (Claude)

**Files:**
- Create: `dashboard/BUILD_GUIDE.md` (Claude), `dashboard/cargurus_inventory_aging.twbx` (Nicholas), `dashboard/screenshots/page{1..5}.png` (Nicholas)

- [ ] **Step 1: Claude writes `dashboard/BUILD_GUIDE.md`.** Written for a first-time Tableau user, it covers:
  1. **Connect** to the `dashboard/extracts/` text files: `listings`, plus each small extract as its own data source. No joins are needed.
  2. **Field setup:**
     - `seller_state` gets the geographic role State/Province.
     - Shares use percent format.
     - Each band is sorted by its `*_order` field.
     - Calculated field `Aged share = AVG([high_inventory_age])`.
  3. **Sheets and dashboard pages** (spec §9). For each sheet: marks, rows/columns, colour, filters, title and caption.
     - **Page 1, Aging overview:** KPI tiles (listings, aged share, median days on market); a DOM histogram; aged share by age band and by mileage band; filters for region, body style and condition.
     - **Page 2, Pricing position:** aged share by deal rating and by price band (sorted by `price_band_order`). The caption states the sign convention and the reverse-causality caveat.
     - **Page 3, Geography:** a filled US map of aged share by state (tooltip n and share), a region bar chart, and the body × mileage × region dice as a highlight table.
     - **Page 4, Dealer concentration:** the slow-dealers table (rank, state, listings, aged share), `segment_concentration` bars of `top_dealer_share`, and the cohort-drift line.
     - **Page 5, Model results:**
       - a PR-AUC bar chart (model × split)
       - the confusion heatmap for the random forest, dealer split (`confusion_long`)
       - the top-15 drivers bar chart for the random forest, permutation, dealer split
       - a caption: associations, not causes; first-sighting snapshot
  4. **Footer:** the attribution text from Global Constraints on every page.
  5. **Save:** **File → Save As** a packaged workbook `dashboard/cargurus_inventory_aging.twbx`. If 2026.3 only offers saving to Tableau Public online, stop and tell Claude; publishing makes it public. Then export each page with **Dashboard → Export Image** to `dashboard/screenshots/`.
  6. **Self-check:** a checklist of the reference numbers in Global Constraints.
- [ ] **Step 2: Commit the guide.** `git add dashboard/BUILD_GUIDE.md && git commit -m "Add Tableau build guide"`
- [ ] **Step 3: Nicholas builds the workbook** following the guide, saves the `.twbx` and exports the five screenshots. Estimated time is 2–3 hours.
- [ ] **Step 4: Claude verifies.** Read the five PNGs and check every reference number, the band order, the price-sign caption and the attribution footer. List any fixes for Nicholas, and repeat until clean.
- [ ] **Step 5: Commit.** `git add dashboard/cargurus_inventory_aging.twbx dashboard/screenshots/ && git commit -m "Add Tableau dashboard workbook and page screenshots"`

## Decisions this plan makes beyond the spec

- **One flat listings extract plus small view extracts,** rather than one CSV per OLAP view. Tableau filters and aggregates the listings directly, which makes the pages interactive. Only logic that is awkward in Tableau (dealer share, rank, observed days) comes precomputed.
- **Nicholas builds the workbook by hand from a guide.** Generating `.twb` XML or driving the Tableau GUI with automation is fragile. Building it himself also prepares him to present it.
- **Extracts are committed** (if `listings.csv` ≤ 15 MB), so the workbook can be rebuilt without MySQL.
