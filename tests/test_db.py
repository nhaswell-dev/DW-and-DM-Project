import os
from contextlib import closing

import pytest

from etl.db import connect, load_env, run_sql_file


def test_load_env_sets_missing_keys_only(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# c\nMYSQL_USER=from_file\nMYSQL_HOST="10.0.0.1"\n\n')
    monkeypatch.setenv("MYSQL_USER", "preset")
    # setenv-then-delenv makes monkeypatch restore MYSQL_HOST's original state at
    # teardown, so the "10.0.0.1" that load_env writes cannot leak into later tests.
    monkeypatch.setenv("MYSQL_HOST", "placeholder")
    monkeypatch.delenv("MYSQL_HOST")
    load_env(env)
    assert os.environ["MYSQL_USER"] == "preset"
    assert os.environ["MYSQL_HOST"] == "10.0.0.1"


def test_run_sql_file_counts_statements(test_conn, tmp_path):
    f = tmp_path / "x.sql"
    f.write_text("CREATE TABLE t1 (a INT);\nINSERT INTO t1 VALUES (1);\n")
    assert run_sql_file(test_conn, f) == 2


@pytest.mark.integration
def test_connect_reaches_mysql_8_or_newer():
    load_env()
    if not os.environ.get("MYSQL_PASSWORD"):
        pytest.skip("MYSQL_PASSWORD not set in .env")
    with closing(connect()) as c, closing(c.cursor()) as cur:
        cur.execute("SELECT VERSION()")
        assert int(cur.fetchone()[0].split(".")[0]) >= 8
