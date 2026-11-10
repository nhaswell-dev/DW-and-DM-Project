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


@pytest.fixture
def real_raw_dir():
    """The materialized canonical CSVs; skips until etl.materialize has been run."""
    raw = REPO_ROOT / "data" / "raw"
    if not (raw / "MANIFEST.csv").exists():
        pytest.skip("data/raw/MANIFEST.csv not found; run python -m etl.materialize first")
    return raw
