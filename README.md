# Used Vehicle Inventory Aging & Market Positioning

A data warehousing and data mining approach to used vehicle inventory aging, built for KSU CS 7050 by
Nicholas Haswell.

The project loads 71 daily CarGurus listing files (66,103 listings first seen from 2026-08-11 to
2026-10-20) into a MySQL star schema, using a reproducible, reconciled Python ETL. It exposes
OLAP views (roll-up, drill-down, slice, dice and dealer concentration), trains classifiers that
predict whether a listing stays on the market more than 30 days (`high_inventory_age`, 8.6% of
listings; best model a random forest with PR-AUC 0.42 against a 0.09 baseline), presents the results
in a five-page Tableau dashboard, and tests a small open language model on text-to-SQL questions
about the warehouse.

## Prerequisites

- **macOS on Apple silicon**, with native Homebrew at `/opt/homebrew`.
- **MySQL 8 or newer.** This project runs on Oracle MySQL Community 26.7 (installed at
  `/usr/local/mysql`). Any MySQL 8+ server works.
- **Python 3.15**, with a virtual environment:

  ```bash
  python3.15 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  ```

- **A MySQL user for the project.** Log in as root (`/usr/local/mysql/bin/mysql -u root -p`) and run:

  ```sql
  CREATE USER 'cargurus'@'localhost' IDENTIFIED BY '<password>';
  CREATE USER 'cargurus'@'127.0.0.1' IDENTIFIED BY '<password>';
  GRANT ALL PRIVILEGES ON cargurus_dw.* TO 'cargurus'@'localhost', 'cargurus'@'127.0.0.1';
  GRANT ALL PRIVILEGES ON cargurus_dw_test.* TO 'cargurus'@'localhost', 'cargurus'@'127.0.0.1';
  ```

- **A `.env` file** (git-ignored). Copy `.env.example` to `.env` and set `MYSQL_PASSWORD` to that
  password.
- **The raw exports** in `CS_DW_DataWarehousing/carguruscom-dataset-main*/` (git-ignored).

## Reproduce end to end

1. **Materialize** one canonical CSV per date into `data/raw/`, with a `MANIFEST.csv`. The exports
   overlap and are iCloud placeholders. This step retries downloads, checks that overlapping copies
   are byte-identical, and writes nothing if any file fails.

   ```bash
   .venv/bin/python -m etl.materialize --source CS_DW_DataWarehousing --dest data/raw
   ```

   Expected output: `71 dates, 66103 rows`. If a file times out, right-click its folder in Finder,
   choose **Download Now**, then re-run.

2. **Rebuild and reconcile the warehouse.** This drops and recreates `cargurus_dw`, applies
   `sql/01_schema.sql` and `sql/02_views_olap.sql`, loads every manifest file (one transaction per
   file), then writes `docs/reconciliation_report.md`.

   ```bash
   .venv/bin/python -m etl.reconcile --rebuild --raw data/raw --report docs/reconciliation_report.md
   ```

   It exits non-zero if any blocking check fails. The blocking checks are: all files loaded,
   per-file row counts, the fact total, unique listing IDs, and no orphan foreign keys.

3. **Run the tests.** Tests that need MySQL use a throwaway `cargurus_dw_test` database. Tests that
   need the real files skip until step 1 has run.

   ```bash
   .venv/bin/python -m pytest -v
   ```

To load new files without a rebuild, use `python -m etl.batch --raw data/raw`. It skips files that
are already loaded, and refuses a different file for a date that's already loaded.

## Warehouse

- **Grain:** `fact_listing` has one row per listing, taken from the first daily file it appears in
  (a first-seen cohort).
- **Dimensions:** `dim_date`, `dim_vehicle` (one row per vehicle configuration), `dim_dealer` and
  `dim_location` (with the US Census region). `etl_source_file` records where each file came from.
- **Target:** `high_inventory_age` is 1 when `days_on_market > 30`, 0 otherwise, and NULL when
  days on market is unknown. `days_on_market` and `days_at_dealer` define or leak the target, so
  they are never model features.
- **Masked fields:** `[PREMIUM]` fields (price, expected price, deal score, VIN) are never stored
  as 0. They are either left out or loaded as NULL.
- **Views:**
  - `v_listing_flat`: one wide row per listing.
  - `v_aging_rollup_geo`: country → region → state roll-up.
  - `v_aging_drill_vehicle`: make → model → trim drill-down.
  - `v_aging_by_segment`, `v_slice_electric_by_state`, `v_slice_cpo_by_make`,
    `v_dice_body_mileage_region` and `v_aging_by_price_position`: segment views, each with
    `top_dealer_share` for dealer concentration.
  - `v_slow_dealers`: dealers with 20 or more listings, ranked by aged share.
  - `v_cohort_drift`: one row per first-seen date.
  - `v_model_dataset` (`sql/03_view_model.sql`): the only input the models read. It contains no
    leaky columns.

## Analysis (EDA and models)

`notebooks/01_eda.ipynb` covers the censoring check, dealer concentration and feature profiles.
`notebooks/02_models.ipynb` fits the baselines, logistic regression and random forest on random,
dealer-grouped and date splits. Both call the tested `mining/` package and write `results/*.csv` and
`results/figures/*.png`. To re-run them:

```bash
.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebooks/01_eda.ipynb
```

```bash
.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebooks/02_models.ipynb
```

`docs/findings_qa.md` answers the project's questions with the numbers.

## Dashboard

Export the Tableau extracts after any rebuild or model re-run:

```bash
.venv/bin/python -m etl.export_extracts
```

This writes `dashboard/extracts/`:
- `listings.csv`: one row per listing, with readable labels and band sort keys.
- Small view extracts: cohort drift, segment concentration, price position and slow dealers.
- Model results: metrics, a long-format confusion matrix and the top drivers.
- `extracts_manifest.csv`: row counts and the export time.

The command exits non-zero if `listings.csv` disagrees with the warehouse. The finished workbook is
`dashboard/cargurus_inventory_aging.twbx` (open it in Tableau Public), with page screenshots in
`dashboard/screenshots/`. To rebuild it from the extracts, follow `dashboard/BUILD_GUIDE.md`.

## Text-to-SQL (optional LLM component)

`llm/` tests whether Qwen2.5-Coder-1.5B-Instruct can answer 25 plain-English questions about the
warehouse by writing SQL, scored by execution accuracy against hand-checked gold queries. It runs on
the course's NRP GPU server from a SQLite copy of the warehouse:

```bash
.venv/bin/python -m etl.export_sqlite --out data/cargurus_dw.sqlite
```

```bash
.venv/bin/python -m llm.validate_gold
```

The second command checks that every gold query returns the same result in MySQL and SQLite.
`llm/NRP_RUN_STEPS.md` walks through the GPU run. The 2026-12-06 run scored 52% zero-shot and 64%
few-shot; predictions and per-difficulty scores are in `llm/results/`.

## Folder map

```
DW-and-DM-Project/
├── README.md               # this file
├── requirements.txt        # pinned Python dependencies
├── CS_DW_DataWarehousing/  # proposal and Phase 1/2 artifacts; raw exports (git-ignored)
├── data/raw/               # materialized canonical CSVs + MANIFEST.csv (git-ignored)
├── sql/
│   ├── 01_schema.sql       # star schema (supersedes the Phase 2 draft)
│   ├── 02_views_olap.sql   # OLAP, dealer-concentration and cohort views
│   └── 03_view_model.sql   # v_model_dataset for the classifiers
├── etl/
│   ├── db.py               # .env loading, connections, SQL file runner
│   ├── parsing.py          # value parsing rules and the target rule
│   ├── regions.py          # US Census four-region map
│   ├── materialize.py      # canonical file per date, iCloud-safe, with manifest
│   ├── loader.py           # transactional single-file loader
│   ├── batch.py            # manifest-driven, idempotent batch load
│   ├── reconcile.py        # rebuild + post-load verification report
│   ├── export_extracts.py  # warehouse + results -> dashboard/extracts/*.csv
│   └── export_sqlite.py    # warehouse -> data/cargurus_dw.sqlite for the NRP run
├── mining/                 # dataset, splits, metrics, models, EDA stats, results tables
├── notebooks/              # 01_eda.ipynb, 02_models.ipynb (committed with outputs)
├── results/                # model metrics, drivers, cross-check, figures
├── dashboard/              # extracts/, BUILD_GUIDE.md, Tableau workbook, screenshots
├── llm/                    # text-to-SQL questions, NRP runner, evaluation, results/
├── tests/                  # pytest for every module above
└── docs/                   # design spec, plans, reconciliation report, findings, video script
```

## Data source and attribution

The data is the free research sample of the **CarGurus.com US Vehicle Listings Dataset** by
Rebrowser. It's free for research and non-commercial use with attribution. See the
[license terms](https://rebrowser.net/free-datasets-for-research#license). Rebrowser is not
affiliated with CarGurus.

```bibtex
@misc{rebrowser_carguruscom,
  author       = {Rebrowser},
  title        = {CarGurus.com US Vehicle Listings Dataset},
  year         = {2026},
  howpublished = {\url{https://rebrowser.net/products/datasets/carguruscom}},
  note         = {Accessed: 2026-11-07}
}
```
