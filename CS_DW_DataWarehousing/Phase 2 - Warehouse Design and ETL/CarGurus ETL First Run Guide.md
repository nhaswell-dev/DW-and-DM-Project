# CarGurus CSV loader: first-run guide

This starter loader imports one dated CSV into the MySQL `cargurus_dw` schema. It stores file lineage, creates or finds dimension rows, inserts one fact row per CSV row, and derives `high_inventory_age` during ETL.

## Before running it

1. Make sure the six tables exist in `cargurus_dw`.
2. Download one canonical CSV from Google Drive into a local folder. Use the original name format, such as `2026-08-11.csv`.
3. If two exports contain the same date, choose only one copy for this first load. The loader rejects a different file for a date that is already loaded.

The initial test uses one ordinary 1,000-row file. A dry run on the Aug. 11 file returned 1,000 rows, 64 columns, 1,000 distinct listing IDs, and no missing `daysOnMarket` values. It made no database changes.

## Set up Python on macOS

Open Terminal in the folder containing `load_one_csv.py`, then run:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

Set the MySQL connection values in that Terminal window. Replace the example user and password locally; do not put your password in the script or upload it to Drive.

```bash
export MYSQL_HOST=127.0.0.1
export MYSQL_PORT=3306
export MYSQL_USER=root
export MYSQL_PASSWORD='YOUR_LOCAL_MYSQL_PASSWORD'
export MYSQL_DATABASE=cargurus_dw
```

## Run a dry run first

```bash
python3 load_one_csv.py --file "/path/to/2026-08-11.csv" --dry-run
```

Check that the date, row count, column count, duplicate-ID count, and missing `daysOnMarket` count look reasonable. The script reports premium placeholders, but it does not load masked price, expected price, deal score, or VIN into the fact table.

## Load one file

After the dry run looks right, remove `--dry-run`:

```bash
python3 load_one_csv.py --file "/path/to/2026-08-11.csv" --source-export "carguruscom-dataset-main"
```

The load is transactional. If an insert fails, the file load rolls back. If the exact file is run again, its SHA-256 is recognized and the duplicate load is skipped. A second, different CSV for a date already loaded is stopped for review.

## Verify the result in MySQL Workbench

Run:

```sql
USE cargurus_dw;

SELECT source_file_name, source_row_count, loaded_row_count, load_status
FROM etl_source_file;

SELECT COUNT(*) AS fact_rows
FROM fact_listing_snapshot;

SELECT high_inventory_age, COUNT(*) AS rows_in_group
FROM fact_listing_snapshot
GROUP BY high_inventory_age
ORDER BY high_inventory_age;
```

For the first 1,000-row file, the source and loaded row counts should both be 1,000. The target is `1` for `daysOnMarket > 30`, `0` for 30 or less, and `NULL` if days on market is missing. Do not use `days_on_market` as a model input when predicting this target.

## Notes

- The script expects the provided table/column names and a MySQL user with permission to insert/select in `cargurus_dw`.
- Run one file first. Load the full date set only after the test file reconciles.
- Keep one selected CSV per date in the first-pass cohort. The two Drive exports overlap on some dates.
- Existing `TINYINT(1)` columns are usable. The revised DDL uses plain `TINYINT` to avoid display-width deprecation warnings on future schema creation.
