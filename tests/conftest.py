import os
from contextlib import closing

import pytest

from etl.db import REPO_ROOT, connect, connect_server, load_env, run_sql_file

TEST_DATABASE = "cargurus_dw_test"


@pytest.fixture
def test_conn():
    """A fresh cargurus_dw_test database with the star schema applied (if it exists yet)."""
    load_env()
    if not os.environ.get("MYSQL_PASSWORD"):
        pytest.skip("MYSQL_PASSWORD not set in .env")
    with closing(connect_server()) as admin, closing(admin.cursor()) as cursor:
        cursor.execute(f"DROP DATABASE IF EXISTS {TEST_DATABASE}")
        cursor.execute(f"CREATE DATABASE {TEST_DATABASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    conn = connect(TEST_DATABASE)
    schema = REPO_ROOT / "sql" / "01_schema.sql"
    if schema.exists():
        run_sql_file(conn, schema)
    yield conn
    conn.close()


def _build_two_file_raw(tmp_path, backwards_listing: str | None = None):
    from etl.materialize import materialize
    from tests.helpers import write_csv

    data = tmp_path / "src" / "carguruscom-dataset-main" / "car-listings" / "data"
    for day, ids in (("2026-01-01", ("A1", "A2")), ("2026-01-02", ("B1", "B2"))):
        write_csv(data / f"{day}.csv", [
            {"listingId": i, "daysOnMarket": dom, "_firstSeenAt": f"{day} 10:00:00.000",
             "_lastSeenAt": f"{day} {'09' if i == backwards_listing else '20'}:00:00.000",
             "sellerId": "100", "sellerState": "OH", "make": "Ford"}
            for i, dom in zip(ids, ("3", "45"))])
    raw = tmp_path / "raw"
    materialize(tmp_path / "src", raw, base_delay_s=0)
    return raw


@pytest.fixture
def two_file_raw(tmp_path):
    """A materialized raw dir (2026-01-01.csv and 2026-01-02.csv, 2 rows each, plus MANIFEST.csv)."""
    return _build_two_file_raw(tmp_path)


@pytest.fixture
def two_file_raw_with_backwards_row(tmp_path):
    """two_file_raw, except listing B2's _lastSeenAt is one hour before its _firstSeenAt."""
    return _build_two_file_raw(tmp_path, backwards_listing="B2")


@pytest.fixture
def model_view(test_conn, two_file_raw):
    """two_file_raw loaded into cargurus_dw_test, with the OLAP and model views applied."""
    from etl.batch import run_batch

    run_batch(test_conn, two_file_raw)
    for name in ("02_views_olap.sql", "03_view_model.sql"):
        run_sql_file(test_conn, REPO_ROOT / "sql" / name)
    return test_conn


@pytest.fixture
def real_raw_dir():
    """The materialized canonical CSVs; skips until etl.materialize has been run."""
    raw = REPO_ROOT / "data" / "raw"
    if not (raw / "MANIFEST.csv").exists():
        pytest.skip("data/raw/MANIFEST.csv not found; run python -m etl.materialize first")
    return raw
