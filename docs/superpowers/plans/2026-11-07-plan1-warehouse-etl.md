# Plan 1: Warehouse, ETL and OLAP Views — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load all 71 canonical CarGurus CSVs (66,103 rows) into a verified MySQL 8.4 star schema with OLAP views. One command rebuilds it from scratch, and a reconciliation report proves the load.

**Architecture:** The pipeline has four stages:
1. `materialize` forces the iCloud-evicted CSVs to download, picks one hash-verified copy per date, and writes `data/raw/` plus `MANIFEST.csv`.
2. `batch` loads the manifest in date order through `loader`. Each file is one transaction, and files already loaded are skipped by hash.
3. `reconcile` runs the source-to-target checks and writes a markdown report.
4. The OLAP views live in `sql/02_views_olap.sql`.

Pure parsing rules sit in their own module, so they can be unit-tested without a database.

**Tech Stack:** Python 3.15.2 (python.org, venv), MySQL 8.4 LTS (native Homebrew `mysql@8.4`), `mysql-connector-python` 26.10.0, `pytest` 9.2.0.

**Spec:** `docs/superpowers/specs/2026-11-07-cargurus-dw-design.md` (sections 2, 3, 4, 5, 6, 7, 11, 14)

**Later plans (not in this one):**
- Plan 2: EDA and models, including `sql/03_view_model.sql`.
- Plan 3: extracts and Tableau dashboard.
- Plan 4: text-to-SQL LLM.

## Global Constraints

- **Python:** create the venv with `/usr/local/bin/python3.15 -m venv .venv` at the repo root, and always run `.venv/bin/python`. Bare `python3` is micromamba 3.9.
- **MySQL:** must come from native Homebrew. `brew --prefix` must print `/opt/homebrew`. Install the formula `mysql@8.4`, whose client is at `/opt/homebrew/opt/mysql@8.4/bin/mysql`.
- **Databases:** `cargurus_dw` holds the real data and `cargurus_dw_test` is used by pytest. Both use `utf8mb4` / `utf8mb4_0900_ai_ci` and InnoDB.
- **Credentials:** read only from the env vars `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`, loaded from the git-ignored `.env`. A password is never committed, printed or typed by Claude.
- **Grain:** one row per listing, in the cohort of the date it was first seen. `listing_id` is unique across the whole fact table.
- **Target rule:** `high_inventory_age` is NULL if `days_on_market` is NULL, 1 if `days_on_market > 30`, otherwise 0.
- **Masked values:** `[PREMIUM]` (any case) becomes NULL, never 0. These premium columns are never read into the warehouse: `vin`, `price`, `expectedPrice`, `dealScore`, `images`, `sellerName`, `sellerStreet`, `sellerLatitude`, `sellerLongitude`, `sellerPhone`, `sellerPhoneSMS`, `sellerWebsite`, `listingUrl`. The `seller_name`, `seller_latitude` and `seller_longitude` columns stay in the schema, always NULL, per spec section 5.
- **Expected real totals** (data as of 2026-11-07): 71 dates, 66,103 rows, 2026-08-11 → 2026-10-20, aged share about 0.086.
- **Source folders:** `CS_DW_DataWarehousing/carguruscom-dataset-main`, `… 2`, `… 3`. Their CSVs are at `car-listings/data/YYYY-MM-DD.csv`.
- **SQL files** are split into statements on `;` at the end of a line. Never put a `;` inside a comment or a string literal in `sql/*.sql`.
- **Git:**
  - Stage only the files the task names, never `git add -A` or `git add .`, because raw data is untracked and other changes are staged.
  - Commit messages carry no attribution lines.
- **Sandbox:** if a MySQL connection from Claude's shell fails with "Operation not permitted", that's the sandbox. Re-run that command with the sandbox disabled, per harness rules.

## Review Focus

1. **iCloud evicts a file mid-run.** `materialize` retries with backoff, then exits non-zero and writes **no** `MANIFEST.csv` and no partial `data/raw/`. Tested in Task 4 with a reader that raises `TimeoutError`.
2. **The same seller ID arrives as `"362744"` in one export and `"362744.0"` in another.** Both must resolve to one dealer, through `as_id` normalization. Tested in Task 2 (unit) and Task 5 (one `dim_dealer` row).
3. **Blank booleans** (`isFranchiseDealer = ""`) mean unknown and load as NULL, never 0. `"TRUE"` and `"False"` are case-insensitive. Tested in Task 2.
4. **A float-formatted integer** (`"25413.0"`) loads as 25413. A true fraction in an integer column (`"13.2"`) becomes NULL rather than being truncated. Tested in Task 2.
5. **`_lastSeenAt` earlier than `_firstSeenAt`.** The row loads unchanged. `reconcile` reports the count as a non-blocking finding and does not fail. Tested in Task 7.

---

## File Structure

| Path | Responsibility |
|---|---|
| `.gitignore`, `.env.example`, `requirements.txt`, `pyproject.toml` | Repo hygiene, pinned deps, pytest config (`pythonpath = ["."]`, marker `integration`) |
| `etl/__init__.py` | Package marker (empty) |
| `etl/db.py` | `.env` loading, connections, running `.sql` files |
| `etl/parsing.py` | Pure value-cleaning rules and the target rule |
| `etl/regions.py` | State → census region map |
| `etl/materialize.py` | Canonical file selection, iCloud-safe reads, manifest |
| `etl/loader.py` | Loads one CSV into the star schema in one transaction |
| `etl/batch.py` | Loads every manifest file in date order |
| `etl/reconcile.py` | Post-load checks and the markdown report |
| `sql/01_schema.sql` | Star schema DDL |
| `sql/02_views_olap.sql` | OLAP views |
| `tests/conftest.py` | `test_conn` fixture (fresh `cargurus_dw_test` + schema per test), `real_raw_dir` fixture |
| `tests/helpers.py` | `HEADER` (all 64 source column names in source order) and `write_csv(path, rows)`, which fills unspecified columns with `""` |
| `tests/test_*.py` | One test module per `etl` module, plus `test_schema.py` and `test_views.py` |
| `README.md` | How to reproduce the warehouse end to end |
| `docs/reconciliation_report.md` | Generated by `reconcile`, committed after the real load |

---

### Task 1: Environment, scaffolding and database connection

**Files:**
- Create: `.gitignore`, `.env.example`, `requirements.txt`, `pyproject.toml`, `etl/__init__.py`, `etl/db.py`, `tests/conftest.py`, `tests/helpers.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Produces:
  - `etl.db.REPO_ROOT: Path`
  - `load_env(path: Path = REPO_ROOT / ".env") -> None`: sets `os.environ` keys only when they're not already set. Ignores blank lines and `#` comments, and strips matching surrounding quotes.
  - `connect(database: str | None = None) -> mysql.connector.MySQLConnection`: calls `load_env()`. `database=None` falls back to `MYSQL_DATABASE`, then `"cargurus_dw"`. Uses `autocommit=False`.
  - `connect_server() -> mysql.connector.MySQLConnection`: same, but with no default database. It's used to `DROP` and `CREATE DATABASE`.
  - `run_sql_file(conn, path: Path) -> int`: returns the number of statements executed.
  - Fixtures:
    - `test_conn`: skips if `MYSQL_PASSWORD` is unset after `load_env()`. Otherwise drops and recreates `cargurus_dw_test`, applies `sql/01_schema.sql` (until Task 3 creates it, the fixture skips schema application if the file is missing), yields a connection, and closes it.
    - `real_raw_dir`: returns `REPO_ROOT / "data/raw"`, or skips if `data/raw/MANIFEST.csv` is absent.
  - `tests.helpers.HEADER: list[str]`, `write_csv(path: Path, rows: list[dict[str, str]]) -> Path` (creates parent dirs)
  - `q(conn, sql: str, params: tuple = ()) -> list[tuple]`: executes and returns `fetchall()`. Every later test module imports it from `tests.helpers`.

- [ ] **Step 1: Resolve the staged deletion of `README.md` and `.gitattributes`** as Nicholas decided at plan review. By default restore them with `git restore --staged README.md .gitattributes`. `README.md` is rewritten in Task 8.
- [ ] **Step 2: Write the repo files.**
  - `.gitignore`:
    - `.venv/`, `.env`, `data/raw/`, `*.sqlite`, `.DS_Store`, `__pycache__/`, `.pytest_cache/`
    - `CS_DW_DataWarehousing/carguruscom-dataset-main*/`
    - `CS_DW_DataWarehousing/Phase 2 - Warehouse Design and ETL/.venv/`
  - `.env.example`: the five `MYSQL_*` keys, with `MYSQL_HOST=127.0.0.1`, `MYSQL_PORT=3306`, `MYSQL_USER=cargurus`, `MYSQL_DATABASE=cargurus_dw` and an empty password.
  - `requirements.txt`: `mysql-connector-python==26.10.0` and `pytest==9.2.0`.
- [ ] **Step 3: Install MySQL.** Run `brew --prefix`, which must print `/opt/homebrew`. Then run `brew install mysql@8.4 && brew services start mysql@8.4`. Expected: `/opt/homebrew/opt/mysql@8.4/bin/mysql --version` prints `8.4.x`, and `file /opt/homebrew/opt/mysql@8.4/bin/mysqld` says `arm64`.
- [ ] **Step 4 (Nicholas): create the app user and `.env`.** Run `/opt/homebrew/opt/mysql@8.4/bin/mysql -u root` and type these, choosing your own password:

  ```sql
  CREATE USER 'cargurus'@'localhost' IDENTIFIED BY '<your password>';
  GRANT ALL PRIVILEGES ON cargurus_dw.* TO 'cargurus'@'localhost';
  GRANT ALL PRIVILEGES ON cargurus_dw_test.* TO 'cargurus'@'localhost';
  ```

  Then run `cp .env.example .env` and put the password in `.env`. Claude never sees or types the password.
- [ ] **Step 5: Create the venv.** Run `/usr/local/bin/python3.15 -m venv .venv && .venv/bin/pip install -r requirements.txt`. Expected: `.venv/bin/python --version` prints `Python 3.15.2`.
- [ ] **Step 6: Write the failing tests** in `tests/test_db.py`:

  ```python
  def test_load_env_sets_missing_keys_only(tmp_path, monkeypatch):
      env = tmp_path / ".env"
      env.write_text('# c\nMYSQL_USER=from_file\nMYSQL_HOST="10.0.0.1"\n\n')
      monkeypatch.setenv("MYSQL_USER", "preset")
      monkeypatch.delenv("MYSQL_HOST", raising=False)
      load_env(env)
      assert os.environ["MYSQL_USER"] == "preset"
      assert os.environ["MYSQL_HOST"] == "10.0.0.1"

  def test_run_sql_file_counts_statements(test_conn, tmp_path):
      f = tmp_path / "x.sql"
      f.write_text("CREATE TABLE t1 (a INT);\nINSERT INTO t1 VALUES (1);\n")
      assert run_sql_file(test_conn, f) == 2

  @pytest.mark.integration
  def test_connect_reaches_mysql_84():
      with closing(connect()) as c, closing(c.cursor()) as cur:
          cur.execute("SELECT VERSION()")
          assert cur.fetchone()[0].startswith("8.4")
  ```

- [ ] **Step 7: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_db.py -v`. Expected: an ImportError, because `etl.db` doesn't exist yet.
- [ ] **Step 8: Implement `etl/db.py`, `tests/conftest.py` and `tests/helpers.py`** to the Interfaces above. `run_sql_file` strips `--` comment lines, splits on `;\n`, skips empty fragments, and commits at the end.
- [ ] **Step 9: Run the tests and confirm they pass.** Run `.venv/bin/python -m pytest tests/test_db.py -v`. Expected: 3 passed.
- [ ] **Step 10: Commit.**

  ```bash
  git add .gitignore .env.example requirements.txt pyproject.toml etl/__init__.py etl/db.py tests/conftest.py tests/helpers.py tests/test_db.py
  git commit -m "Set up Python 3.15 env, MySQL 8.4 connection helpers and test fixtures"
  ```

### Task 2: Parsing rules and census regions

**Files:**
- Create: `etl/parsing.py`, `etl/regions.py`
- Test: `tests/test_parsing.py`, `tests/test_regions.py`

**Interfaces:**
- Produces, in `etl.parsing`:
  - `clean(value: object) -> str | None`: strips whitespace. `""`, `null`, `none`, `nan`, `n/a` and `[premium]` (any case) become None.
  - `as_int(value) -> int | None`: strips `,` and `$`. Returns None if the value isn't integral.
  - `as_decimal(value, scale: int = 2) -> Decimal | None`
  - `as_bool(value) -> int | None`: `true/1/yes/y` → 1, `false/0/no/n` → 0, anything else → None.
  - `as_id(value) -> str | None`: strips a trailing `.0` from all-digit IDs.
  - `as_datetime(value) -> datetime | None`: accepts `%Y-%m-%d %H:%M:%S.%f` and `%Y-%m-%d %H:%M:%S`.
  - `digest(values: list[object]) -> str`: SHA-256 hex of compact JSON, using the Phase 2 algorithm.
  - `high_inventory_age(days_on_market: int | None) -> int | None`
- Produces, in `etl.regions`:
  - `CENSUS_REGION: dict[str, str]`: the 50 states plus DC → `Northeast`, `Midwest`, `South` or `West`, using the US Census Bureau 4-region map, with DC in South.
  - `census_region(state: str | None) -> str | None`: case-insensitive. Unknown codes (for example `PR`) and None return None.

- [ ] **Step 1: Write the failing tests:**

  ```python
  @pytest.mark.parametrize("raw,expected", [("2016", 2016), ("25413.0", 25413), ("13.2", None),
      ("1,234", 1234), ("$5", 5), ("-3030", -3030), ("[PREMIUM]", None), ("[premium]", None), ("", None), (None, None)])
  def test_as_int(raw, expected): assert as_int(raw) == expected

  def test_as_decimal():
      assert as_decimal("-1133") == Decimal("-1133.00")
      assert as_decimal("4.75") == Decimal("4.75")
      assert as_decimal("abc") is None

  @pytest.mark.parametrize("raw,expected", [("true", 1), ("TRUE", 1), ("False", 0), ("0", 0), ("", None), ("maybe", None)])
  def test_as_bool(raw, expected): assert as_bool(raw) == expected

  @pytest.mark.parametrize("raw,expected", [("362744", "362744"), ("362744.0", "362744"), (" 362744 ", "362744"),
      ("t115495", "t115495"), ("", None)])
  def test_as_id(raw, expected): assert as_id(raw) == expected

  def test_as_datetime():
      assert as_datetime("2026-08-12 21:31:13.677") == datetime(2026, 8, 12, 21, 31, 13, 677000)
      assert as_datetime("2026-08-12 21:31:13") == datetime(2026, 8, 12, 21, 31, 13)
      assert as_datetime("yesterday") is None

  @pytest.mark.parametrize("dom,expected", [(None, None), (0, 0), (30, 0), (31, 1)])
  def test_high_inventory_age(dom, expected): assert high_inventory_age(dom) == expected

  def test_digest_is_stable(): assert digest(["a", None, 1]) == digest(["a", None, 1]) != digest(["a", None, 2])

  # tests/test_regions.py
  def test_census_region():
      assert len(CENSUS_REGION) == 51
      assert census_region("ga") == "South" and census_region("DC") == "South"
      assert census_region("NY") == "Northeast" and census_region("OH") == "Midwest" and census_region("CA") == "West"
      assert census_region("PR") is None and census_region(None) is None
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_parsing.py tests/test_regions.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `etl/parsing.py` and `etl/regions.py`.** Port `clean`, `as_int`, `as_decimal`, `as_bool` and `digest` from `CS_DW_DataWarehousing/Phase 2 - Warehouse Design and ETL/load_one_csv.py:20-64`, then add the new functions.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: all pass.
- [ ] **Step 5: Commit.**

  ```bash
  git add etl/parsing.py etl/regions.py tests/test_parsing.py tests/test_regions.py
  git commit -m "Add value parsing rules, target rule and census region map"
  ```

### Task 3: Star schema

**Files:**
- Create: `sql/01_schema.sql`
- Test: `tests/test_schema.py`

**Interfaces:**
- Consumes: `run_sql_file`, `test_conn` (Task 1).
- Produces these tables. Unless stated, columns are nullable, and all surrogate keys are `BIGINT UNSIGNED AUTO_INCREMENT` primary keys.

| Table | Columns (in order) | Keys / notes |
|---|---|---|
| `etl_source_file` | as in the Phase 2 draft (`CarGurus Phase 2 Proposed Schema (current).sql:10-24`) | unchanged |
| `dim_date` | Phase 2 columns + `iso_week TINYINT UNSIGNED NOT NULL` after `month_name` | PK `date_key` (`YYYYMMDD`) |
| `dim_vehicle` | `vehicle_key`, `vehicle_profile_hash CHAR(64) NOT NULL`, `model_year SMALLINT UNSIGNED`, `make`, `model`, `trim_name`, `body_style`, `fuel_type`, `drivetrain`, `transmission`, `engine`, `vehicle_condition` | UNIQUE `vehicle_profile_hash`. No `vehicle_natural_key` or `source_car_id`. Index (`make`, `model`, `model_year`) |
| `dim_dealer` | as in Phase 2 | UNIQUE (`seller_id`, `dealer_profile_hash`) |
| `dim_location` | Phase 2 columns + `census_region VARCHAR(10)` after `seller_state` | UNIQUE `location_natural_key`. Index (`census_region`, `seller_state`) |
| `fact_listing` | `listing_key`, `first_seen_date_key INT UNSIGNED NOT NULL`, `source_file_id BIGINT UNSIGNED NOT NULL`, `source_row_number INT UNSIGNED NOT NULL`, `listing_id VARCHAR(32) NOT NULL`, `vehicle_key`, `dealer_key`, `location_key`, `first_seen_at DATETIME(3)`, `last_seen_at DATETIME(3)`, `mileage INT UNSIGNED`, `days_on_market INT UNSIGNED`, `days_at_dealer INT UNSIGNED`, `price_differential DECIMAL(12,2)`, `deal_rating_key VARCHAR(20)`, `accident_count TINYINT UNSIGNED`, `owner_count TINYINT UNSIGNED`, `has_vehicle_history_report TINYINT`, `images_count SMALLINT UNSIGNED`, `options_count SMALLINT UNSIGNED`, `high_inventory_age TINYINT` | UNIQUE `listing_id`, UNIQUE (`source_file_id`, `source_row_number`). 5 FKs (date, source file, vehicle, dealer, location). Index (`first_seen_date_key`, `high_inventory_age`) |

The file contains **no** `CREATE DATABASE` or `USE` statement, because `run_sql_file` applies it to the connection's current database. Tables use `CREATE TABLE IF NOT EXISTS`, in dependency order.

- [ ] **Step 1: Write the failing tests:**

  ```python
  def cols(conn, table):
      cur = conn.cursor(); cur.execute(
          "SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s "
          "ORDER BY ordinal_position", (table,)); return [r[0] for r in cur.fetchall()]

  def test_fact_listing_columns(test_conn):
      assert cols(test_conn, "fact_listing") == ["listing_key", "first_seen_date_key", "source_file_id", "source_row_number",
          "listing_id", "vehicle_key", "dealer_key", "location_key", "first_seen_at", "last_seen_at", "mileage",
          "days_on_market", "days_at_dealer", "price_differential", "deal_rating_key", "accident_count", "owner_count",
          "has_vehicle_history_report", "images_count", "options_count", "high_inventory_age"]

  def test_dimension_changes(test_conn):
      assert "source_car_id" not in cols(test_conn, "dim_vehicle")
      assert "census_region" in cols(test_conn, "dim_location")
      assert "iso_week" in cols(test_conn, "dim_date")

  def test_fact_constraints(test_conn):
      cur = test_conn.cursor()
      cur.execute("SELECT COUNT(*) FROM information_schema.referential_constraints "
                  "WHERE constraint_schema=DATABASE() AND table_name='fact_listing'")
      assert cur.fetchone()[0] == 5
      cur.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() "
                  "AND table_name='fact_listing' AND index_name<>'PRIMARY' AND non_unique=0 AND column_name='listing_id'")
      assert cur.fetchone()[0] == 1

  def test_schema_is_rerunnable(test_conn):
      run_sql_file(test_conn, REPO_ROOT / "sql/01_schema.sql")   # second application must not error
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_schema.py -v`. Expected: FAIL, because the fixture skips schema application and the tables are missing.
- [ ] **Step 3: Write `sql/01_schema.sql`** to the table above.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 4 passed.
- [ ] **Step 5: Commit.**

  ```bash
  git add sql/01_schema.sql tests/test_schema.py
  git commit -m "Add revised star schema: first-seen grain, deal rating, census region"
  ```

### Task 4: Materialize canonical files

**Files:**
- Create: `etl/materialize.py`
- Test: `tests/test_materialize.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) ManifestRow(date: str, file_name: str, source_folder: str, sha256: str, row_count: int)`
  - `MANIFEST_FIELDS = ["date", "file_name", "source_folder", "sha256", "row_count"]`
  - Exceptions: `MaterializeError(Exception)`, `HashMismatchError(MaterializeError)`
  - `discover_candidates(source_root: Path) -> dict[str, list[Path]]`: globs `carguruscom-dataset-main*/car-listings/data/????-??-??.csv`. Each date's list is sorted by folder name.
  - `read_bytes_with_retry(path: Path, attempts: int = 6, base_delay_s: float = 2.0, reader: Callable[[Path], bytes] = Path.read_bytes) -> bytes`: on `TimeoutError` or `OSError`, sleeps `base_delay_s * 2**i`. Raises `MaterializeError` naming the path after the last attempt.
  - `count_rows(data: bytes) -> int`: data rows parsed with `csv` (descriptions contain quoted newlines, so line counts are wrong).
  - `materialize(source_root: Path, dest_dir: Path, reader=Path.read_bytes, base_delay_s: float = 2.0) -> list[ManifestRow]`. It:
    - reads **every** candidate first;
    - raises `HashMismatchError(date)` if copies of a date differ;
    - only after all reads succeed, writes `dest_dir/YYYY-MM-DD.csv` for the first folder's copy, and writes `MANIFEST.csv` last (to a temp file, then `os.replace`).
  - CLI: `python -m etl.materialize --source CS_DW_DataWarehousing --dest data/raw` prints `N dates, M rows`. Exits 1 with the error message on `MaterializeError`.

- [ ] **Step 1: Write the failing tests.** Use `tmp_path`, with fake export folders built by `tests.helpers.write_csv`:

  ```python
  def test_overlapping_identical_copies_pick_first_folder(tmp_path): ...
      # export "carguruscom-dataset-main" and "carguruscom-dataset-main 2" both hold 2026-09-02.csv (same rows)
      rows = materialize(src, dest)
      assert [r.date for r in rows] == ["2026-09-01", "2026-09-02"]
      assert rows[1].source_folder == "carguruscom-dataset-main"
      assert (dest / "MANIFEST.csv").exists()

  def test_differing_copies_raise_and_write_nothing(tmp_path): ...
      with pytest.raises(HashMismatchError, match="2026-09-02"): materialize(src, dest)
      assert not (dest / "MANIFEST.csv").exists() and not list(dest.glob("*.csv"))

  def test_flaky_reader_recovers(tmp_path): ...   # reader raises TimeoutError twice per file, then returns bytes
      assert len(materialize(src, dest, reader=flaky, base_delay_s=0)) == 2

  def test_always_failing_file_aborts_without_manifest(tmp_path): ...
      with pytest.raises(MaterializeError): materialize(src, dest, reader=dead_for_one_file, base_delay_s=0)
      assert not (dest / "MANIFEST.csv").exists()

  def test_count_rows_handles_quoted_newlines():
      assert count_rows(b'listingId,description\n1,"line one\nline two"\n2,x\n') == 2
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_materialize.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `etl/materialize.py`** to the Interfaces.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 5 passed.
- [ ] **Step 5: Run it on the real data.** Run `.venv/bin/python -m etl.materialize --source CS_DW_DataWarehousing --dest data/raw`. Expected: `71 dates, 66103 rows`, and `data/raw/` holds 71 CSVs plus `MANIFEST.csv`. If it exits on a timeout, Nicholas right-clicks the named folder in Finder and chooses **Download Now**, then the command is re-run.
- [ ] **Step 6: Commit.**

  ```bash
  git add etl/materialize.py tests/test_materialize.py
  git commit -m "Add iCloud-safe materialization of canonical CSVs with manifest"
  ```

### Task 5: Single-file loader

**Files:**
- Create: `etl/loader.py`
- Test: `tests/test_loader.py`

**Interfaces:**
- Consumes: everything in `etl.parsing`, `census_region` (Task 2), `test_conn`, `write_csv` (Task 1), schema (Task 3).
- Produces:
  - `@dataclass Snapshot(date: date, sha256: str, rows: list[dict[str, str | None]], headers: list[str])`. Row keys are the source headers, stripped and casefolded.
  - `REQUIRED_COLUMNS = {"listingid", "daysonmarket", "_firstseenat"}`
  - `read_snapshot(path: Path) -> Snapshot`: the filename must be exactly `YYYY-MM-DD.csv`.
  - `@dataclass LoadResult(status: str, rows: int, source_file_id: int | None)`, where status is `"LOADED"` or `"SKIPPED"`.
  - `DateAlreadyLoadedError(Exception)`
  - `load_file(conn, path: Path, source_export: str, *, allow_date_revision: bool = False) -> LoadResult`. It runs as one transaction and rolls back fully on any error. It keeps the Phase 2 behavior:
    - an already-loaded file (same hash) returns `SKIPPED`;
    - a different file for an already-loaded date raises `DateAlreadyLoadedError` unless `allow_date_revision`;
    - `etl_source_file` moves from `PENDING` to `LOADED`.
- **Dimension rules:**
  - **Vehicle** profile, in this order: `year, make, model, trim, bodystyle, fueltype, drivetrain, transmission, engine, vehiclecondition`. Key = `digest(profile)`. All-None gives a NULL `vehicle_key`.
  - **Dealer:** `seller_id = as_id(sellerid)`. Profile, in this order: `sellertype, isfranchisedealer, sellersalesstatus, sellerrating, sellerreviewcount`.
  - **Location:** natural key = `digest([country, state, city, postal])`. `census_region` is derived.
  - Each dimension is cached per file (port the cache pattern from Phase 2 `load_one_csv.py:132-193`).
- **Fact mapping:**
  - `listing_id = as_id(listingid)`
  - `first_seen_at` / `last_seen_at = as_datetime(...)`
  - `deal_rating_key = clean(dealratingkey)`
  - `images_count`, `options_count`, `mileage`, `days_on_market`, `days_at_dealer`, `accident_count`, `owner_count` = `as_int`
  - `price_differential = as_decimal`
  - `has_vehicle_history_report = as_bool`
  - `high_inventory_age = high_inventory_age(days_on_market)`

- [ ] **Step 1: Write the failing tests.** Synthetic CSV `2026-01-05.csv`, 6 rows written with `write_csv`:
  - L1: DOM `31`, seller `362744`, config A
  - L2: DOM `30`, seller `362744.0`, config A
  - L3: DOM `""`
  - L4: `price=[PREMIUM]`, `priceDifferential=-3030`
  - L5: `isFranchiseDealer=""`
  - L6: `_lastSeenAt` earlier than `_firstSeenAt`

  ```python
  def test_load_maps_rows(test_conn, synthetic_csv):
      assert load_file(test_conn, synthetic_csv, "synthetic").status == "LOADED"
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(6,)]
      assert q(test_conn, "SELECT listing_id, high_inventory_age FROM fact_listing WHERE listing_id IN ('L1','L2','L3') "
               "ORDER BY listing_id") == [("L1", 1), ("L2", 0), ("L3", None)]
      assert q(test_conn, "SELECT price_differential FROM fact_listing WHERE listing_id='L4'") == [(Decimal("-3030.00"),)]
      assert q(test_conn, "SELECT COUNT(*) FROM dim_dealer WHERE seller_id='362744'") == [(1,)]
      assert q(test_conn, "SELECT COUNT(DISTINCT vehicle_key) FROM fact_listing WHERE listing_id IN ('L1','L2')") == [(1,)]
      assert q(test_conn, "SELECT d.is_franchise_dealer FROM fact_listing f JOIN dim_dealer d USING (dealer_key) "
               "WHERE f.listing_id='L5'") == [(None,)]
      assert q(test_conn, "SELECT census_region FROM dim_location WHERE seller_state='GA'") == [("South",)]

  def test_same_file_twice_is_skipped(test_conn, synthetic_csv):
      load_file(test_conn, synthetic_csv, "s")
      assert load_file(test_conn, synthetic_csv, "s").status == "SKIPPED"
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(6,)]

  def test_different_file_same_date_is_rejected(test_conn, synthetic_csv, tmp_path):
      load_file(test_conn, synthetic_csv, "s")
      other = write_csv(tmp_path / "other" / "2026-01-05.csv", [{"listingId": "L9", "daysOnMarket": "1",
                         "_firstSeenAt": "2026-01-05 10:00:00.000"}])
      with pytest.raises(DateAlreadyLoadedError): load_file(test_conn, other, "s")
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing WHERE listing_id='L9'") == [(0,)]

  def test_duplicate_listing_id_rolls_back_whole_file(test_conn, tmp_path):
      dup = write_csv(tmp_path / "2026-01-06.csv", [{"listingId": "D1", "daysOnMarket": "1",
              "_firstSeenAt": "2026-01-06 10:00:00.000"}] * 2)
      with pytest.raises(Exception): load_file(test_conn, dup, "s")
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(0,)]
      assert q(test_conn, "SELECT COUNT(*) FROM etl_source_file WHERE load_status='LOADED'") == [(0,)]

  @pytest.mark.integration
  def test_real_file_loads_1000_rows(test_conn, real_raw_dir):
      assert load_file(test_conn, real_raw_dir / "2026-08-11.csv", "real").rows == 1000
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_loader.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `etl/loader.py`** to the Interfaces. Port the transaction, hash-skip and revision-guard flow from Phase 2 `load_one_csv.py:196-276`. Batch the fact inserts with `executemany`.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 5 passed.
- [ ] **Step 5: Commit.**

  ```bash
  git add etl/loader.py tests/test_loader.py
  git commit -m "Add transactional single-file loader for the revised schema"
  ```

### Task 6: Batch load from the manifest

**Files:**
- Create: `etl/batch.py`
- Test: `tests/test_batch.py`

**Interfaces:**
- Consumes: `ManifestRow`, `MANIFEST_FIELDS` (Task 4), `load_file`, `LoadResult` (Task 5).
- Produces:
  - `read_manifest(raw_dir: Path) -> list[ManifestRow]`: raises `FileNotFoundError` if `MANIFEST.csv` is missing. Rows are sorted by date.
  - `ManifestMismatchError(Exception)`
  - `@dataclass BatchResult(loaded: int, skipped: int, rows: int)`
  - `run_batch(conn, raw_dir: Path) -> BatchResult`: before loading each file, it re-hashes the file and raises `ManifestMismatchError` naming the file if the hash differs from the manifest. `source_export` = `ManifestRow.source_folder`. It stops at the first exception, letting it propagate.
  - CLI: `python -m etl.batch --raw data/raw [--database cargurus_dw]` prints `loaded=…, skipped=…, rows=…`. Exits 1 on error.

- [ ] **Step 1: Write the failing tests.** Add the fixture `two_file_raw` to `tests/conftest.py`, so Task 7 can reuse it. It builds a fake export folder holding `2026-01-01.csv` and `2026-01-02.csv`, 2 rows each, written with `write_csv`. It then runs `materialize` from Task 4 into `tmp_path / "raw"` and returns that directory.

  ```python
  def test_batch_is_idempotent(test_conn, two_file_raw):
      assert run_batch(test_conn, two_file_raw) == BatchResult(loaded=2, skipped=0, rows=4)
      assert run_batch(test_conn, two_file_raw) == BatchResult(loaded=0, skipped=2, rows=0)
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(4,)]

  def test_tampered_file_stops_before_loading_it(test_conn, two_file_raw):
      (two_file_raw / "2026-01-02.csv").write_bytes(b"listingId,daysOnMarket,_firstSeenAt\nX,1,2026-01-02 00:00:00\n")
      with pytest.raises(ManifestMismatchError, match="2026-01-02.csv"): run_batch(test_conn, two_file_raw)
      assert q(test_conn, "SELECT COUNT(*) FROM fact_listing WHERE listing_id='X'") == [(0,)]

  def test_missing_manifest(tmp_path):
      with pytest.raises(FileNotFoundError): read_manifest(tmp_path)
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_batch.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `etl/batch.py`** to the Interfaces.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 3 passed.
- [ ] **Step 5: Commit.**

  ```bash
  git add etl/batch.py tests/test_batch.py
  git commit -m "Add manifest-driven, idempotent batch loader"
  ```

### Task 7: Reconciliation, then the real full load

**Files:**
- Create: `etl/reconcile.py`, `docs/reconciliation_report.md` (generated)
- Test: `tests/test_reconcile.py`

**Interfaces:**
- Consumes: `read_manifest`, `run_batch` (Task 6), `connect`, `run_sql_file` (Task 1).
- Produces:
  - `@dataclass CheckResult(name: str, passed: bool, detail: str, blocking: bool)`
  - `run_checks(conn, manifest: list[ManifestRow]) -> list[CheckResult]`, with these checks in this order:

    | Check | Blocking? | What it verifies |
    |---|---|---|
    | `files_loaded` | yes | every manifest sha256 is in `etl_source_file` as `LOADED` |
    | `row_counts_match` | yes | per file, manifest `row_count` = `source_row_count` = `loaded_row_count` = fact rows for that `source_file_id` |
    | `fact_total` | yes | fact rows = sum of manifest row counts |
    | `no_duplicate_listing_ids` | yes | no repeated `listing_id` |
    | `no_orphan_fks` | yes | for each of the 5 FKs, zero non-NULL keys without a parent row |
    | `null_rates` | no | detail is a markdown table of the NULL share for each fact column, to 3 decimals |
    | `target_distribution` | no | counts of 0, 1 and NULL, plus the aged share |
    | `last_seen_before_first_seen` | no | detail gives the count |

  - `write_report(results: list[CheckResult], path: Path) -> None`: markdown with a run timestamp, a pass/fail table, then each non-blocking detail.
  - CLI: `python -m etl.reconcile --raw data/raw --report docs/reconciliation_report.md [--database cargurus_dw]` exits 1 if any blocking check fails.
  - `rebuild(database: str, raw_dir: Path) -> None`: through `connect_server()`, drops and creates `database`, applies `sql/01_schema.sql` and, if it exists, `sql/02_views_olap.sql`, then runs `run_batch`. CLI flag: `python -m etl.reconcile --rebuild …` runs `rebuild` first, then the checks.

- [ ] **Step 1: Write the failing tests.** Add the fixture `two_file_raw_with_backwards_row` to `tests/conftest.py`. It's `two_file_raw`, except one row's `_lastSeenAt` is one hour before its `_firstSeenAt`.

  ```python
  def by_name(results): return {r.name: r for r in results}

  def test_clean_load_passes(test_conn, two_file_raw):
      run_batch(test_conn, two_file_raw)
      r = by_name(run_checks(test_conn, read_manifest(two_file_raw)))
      assert all(x.passed for x in r.values() if x.blocking)

  def test_missing_fact_row_fails(test_conn, two_file_raw):
      run_batch(test_conn, two_file_raw)
      test_conn.cursor().execute("DELETE FROM fact_listing LIMIT 1"); test_conn.commit()
      r = by_name(run_checks(test_conn, read_manifest(two_file_raw)))
      assert not r["fact_total"].passed and not r["row_counts_match"].passed

  def test_unloaded_manifest_entry_fails(test_conn, two_file_raw):
      run_batch(test_conn, two_file_raw)
      extra = read_manifest(two_file_raw) + [ManifestRow("2026-01-03", "2026-01-03.csv", "x", "0" * 64, 5)]
      assert not by_name(run_checks(test_conn, extra))["files_loaded"].passed

  def test_last_seen_before_first_seen_is_reported_not_failed(test_conn, two_file_raw_with_backwards_row):
      run_batch(test_conn, two_file_raw_with_backwards_row)
      r = by_name(run_checks(test_conn, read_manifest(two_file_raw_with_backwards_row)))
      assert "1" in r["last_seen_before_first_seen"].detail and r["last_seen_before_first_seen"].passed

  @pytest.mark.integration
  def test_two_real_files_reconcile(test_conn, real_raw_dir, tmp_path):   # spec section 11 integration test
      first_two = read_manifest(real_raw_dir)[:2]
      sub = tmp_path / "raw"; sub.mkdir()
      for m in first_two: shutil.copy(real_raw_dir / m.file_name, sub / m.file_name)
      write_manifest(sub, first_two)   # tests.helpers: writes MANIFEST.csv with MANIFEST_FIELDS
      run_batch(test_conn, sub)
      assert all(x.passed for x in run_checks(test_conn, first_two) if x.blocking)
  ```

  Add `write_manifest(dir: Path, rows: list[ManifestRow]) -> Path` to `tests/helpers.py` for this test.

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_reconcile.py -v`. Expected: an ImportError.
- [ ] **Step 3: Implement `etl/reconcile.py`** to the Interfaces.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 5 passed.
- [ ] **Step 5: Run the real full load.** Run `.venv/bin/python -m etl.reconcile --rebuild --raw data/raw --report docs/reconciliation_report.md`. Expected:
  - exit 0
  - the report shows every blocking check passed, 71 files and 66,103 fact rows
  - aged share about 0.086

  Show Nicholas the report.
- [ ] **Step 6: Run the whole suite.** Run `.venv/bin/python -m pytest -v`. Expected: all pass.
- [ ] **Step 7: Commit.**

  ```bash
  git add etl/reconcile.py tests/test_reconcile.py docs/reconciliation_report.md
  git commit -m "Add reconciliation checks and report; full load reconciles 71 files, 66,103 rows"
  ```

### Task 8: OLAP views, README and clean-rebuild verification

**Files:**
- Create: `sql/02_views_olap.sql`, `tests/test_views.py`
- Modify: `README.md` (full rewrite)

**Interfaces:**
- Consumes: the schema (Task 3), `run_batch`, `rebuild` (Tasks 6–7).
- Produces these views. Each aggregate view carries the **measures** `n_listings`, `n_dealers` (distinct `seller_id`), `n_aged`, `share_aged` (= `n_aged / NULLIF(COUNT(high_inventory_age),0)`, `DECIMAL(6,4)`) and `avg_days_on_market` (`DECIMAL(8,2)`).

| View | Grouping / content | Extra columns |
|---|---|---|
| `v_listing_flat` | fact LEFT JOIN all dimensions, one row per listing | `first_seen_date`, `vehicle_age` (= `YEAR(first_seen_date) - model_year`), `mileage_band`, `price_diff_band`, and every dimension attribute |
| `v_aging_rollup_geo` | `country` → `census_region` → `seller_state`, `WITH ROLLUP` | measures + `rollup_level` (= `GROUPING(country) + GROUPING(census_region) + GROUPING(seller_state)`: 0 = state row, 3 = grand total) |
| `v_aging_drill_vehicle` | `make` → `model` → `trim_name`, `WITH ROLLUP` | measures + `rollup_level` (same scheme over `make`, `model`, `trim_name`) |
| `v_aging_by_segment` | `body_style`, `fuel_type`, `vehicle_condition` | measures + `top_dealer_share` |
| `v_slice_electric_by_state` | `WHERE fuel_type='Electric'`, by `seller_state` | measures + `top_dealer_share` |
| `v_slice_cpo_by_make` | `WHERE vehicle_condition='CPO'`, by `make` | measures + `top_dealer_share` |
| `v_dice_body_mileage_region` | `body_style` × `mileage_band` × `census_region` | measures + `top_dealer_share` |
| `v_aging_by_price_position` | `deal_rating_key` × `price_diff_band` | measures + `top_dealer_share` |
| `v_slow_dealers` | by `seller_id` (with `seller_type`, `seller_state`), `HAVING n_listings >= 20` | measures |
| `v_cohort_drift` | by `first_seen_date` | measures + `avg_observed_days` (= `AVG(TIMESTAMPDIFF(HOUR, first_seen_at, last_seen_at))/24`, `DECIMAL(8,2)`) |

- **Bands:**
  - `mileage_band`: `[0,25000)` → `'0-25k'`, `[25000,50000)` → `'25-50k'`, `[50000,75000)` → `'50-75k'`, `[75000,100000)` → `'75-100k'`, `[100000,150000)` → `'100-150k'`, `>=150000` → `'150k+'`, NULL → NULL.
  - `price_diff_band`: `<= -2000` → `'below_market_2k+'`, `(-2000,0)` → `'below_market_0-2k'`, `[0,2000)` → `'above_market_0-2k'`, `>= 2000` → `'above_market_2k+'`, NULL → NULL.
- **`top_dealer_share`:** within each group, the largest single dealer's listing count divided by `n_listings`, `DECIMAL(6,4)`. Compute it with a CTE of dealer counts per group joined back to the group.
- **Deviation from spec section 7:** the two `WITH ROLLUP` views omit `top_dealer_share`, because a per-dealer CTE doesn't combine cleanly with rollup subtotals. Dealer concentration is still covered by the four segment views and `v_slow_dealers`.

- [ ] **Step 1: Write the failing tests.** Fixture `view_data`: synthetic files loaded through `run_batch`, then `sql/02_views_olap.sql` applied. They hold:
  - dealer `A` with 21 listings, 7 of them aged, in TX
  - dealer `B` with 3 listings in NY
  - mileages `24999`, `25000` and `150000` on three of A's listings
  - two first-seen dates

  ```python
  def test_rollup_grand_total_matches_fact(test_conn, view_data):
      assert q(test_conn, "SELECT n_listings, n_aged FROM v_aging_rollup_geo WHERE rollup_level = 3") == [(24, 7)]

  def test_mileage_band_boundaries(test_conn, view_data):
      got = dict(q(test_conn, "SELECT mileage, mileage_band FROM v_listing_flat WHERE mileage IN (24999,25000,150000)"))
      assert got == {24999: "0-25k", 25000: "25-50k", 150000: "150k+"}

  def test_top_dealer_share(test_conn, view_data):   # all 24 listings share one body/fuel/condition segment
      assert q(test_conn, "SELECT n_dealers, top_dealer_share FROM v_aging_by_segment") == [(2, Decimal("0.8750"))]

  def test_slow_dealers_threshold(test_conn, view_data):
      assert q(test_conn, "SELECT seller_id, n_listings, share_aged FROM v_slow_dealers") == [("A", 21, Decimal("0.3333"))]

  def test_cohort_drift_one_row_per_date(test_conn, view_data):
      assert len(q(test_conn, "SELECT * FROM v_cohort_drift")) == 2

  VIEW_NAMES = ["v_listing_flat", "v_aging_rollup_geo", "v_aging_drill_vehicle", "v_aging_by_segment",
                "v_slice_electric_by_state", "v_slice_cpo_by_make", "v_dice_body_mileage_region",
                "v_aging_by_price_position", "v_slow_dealers", "v_cohort_drift"]

  def test_every_view_selects(test_conn, view_data):
      for v in VIEW_NAMES: q(test_conn, f"SELECT * FROM {v} LIMIT 1")
  ```

- [ ] **Step 2: Run the tests and confirm they fail.** Run `.venv/bin/python -m pytest tests/test_views.py -v`. Expected: FAIL, because the views don't exist.
- [ ] **Step 3: Write `sql/02_views_olap.sql`** to the table above. Use `CREATE OR REPLACE VIEW`, ordered so `v_listing_flat` comes first and the other views build on it.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: 6 passed.
- [ ] **Step 5: Rewrite `README.md`.** Cover: what the project is, prerequisites (native Homebrew, `mysql@8.4`, Python 3.15 venv, `.env`), the three commands (`materialize`, `reconcile --rebuild`, `pytest`), the folder map from spec section 4, and the dataset attribution (the Rebrowser citation from the dataset README).
- [ ] **Step 6: Verify a clean rebuild.** Run `.venv/bin/python -m etl.reconcile --rebuild --raw data/raw --report docs/reconciliation_report.md && .venv/bin/python -m pytest -v`. Expected:
  - exit 0
  - every blocking check passes, with 71 files and 66,103 rows
  - all tests pass
  - `SELECT n_listings FROM v_aging_rollup_geo WHERE rollup_level = 3` returns 66103
- [ ] **Step 7: Commit.**

  ```bash
  git add sql/02_views_olap.sql tests/test_views.py README.md docs/reconciliation_report.md
  git commit -m "Add OLAP views with dealer concentration and cohort drift; README; clean rebuild verified"
  ```
