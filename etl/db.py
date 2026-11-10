"""Connection helpers for the cargurus_dw MySQL warehouse.

Credentials come only from environment variables, which load_env() fills
from the git-ignored .env file at the repository root.
"""

from __future__ import annotations

import os
import re
from contextlib import closing
from pathlib import Path

import mysql.connector

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_DATABASE = "cargurus_dw"


def load_env(path: Path = REPO_ROOT / ".env") -> None:
    """Copy KEY=VALUE lines from path into os.environ without overriding set keys."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _server_params() -> dict:
    load_env()
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "cargurus"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "autocommit": False,
    }


def connect(database: str | None = None) -> mysql.connector.MySQLConnection:
    """Connect to one database (default: $MYSQL_DATABASE, then cargurus_dw)."""
    params = _server_params()
    params["database"] = database or os.getenv("MYSQL_DATABASE") or DEFAULT_DATABASE
    return mysql.connector.connect(**params)


def connect_server() -> mysql.connector.MySQLConnection:
    """Connect with no default database, for CREATE/DROP DATABASE."""
    return mysql.connector.connect(**_server_params())


def run_sql_file(conn, path: Path) -> int:
    """Execute every statement in a .sql file and commit; return the statement count.

    Statements end with ';' at the end of a line. Lines starting with '--' are dropped.
    """
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("--")]
    statements = [s.strip() for s in re.split(r";[ \t]*\n", "\n".join(lines) + "\n") if s.strip()]
    with closing(conn.cursor()) as cursor:
        for statement in statements:
            cursor.execute(statement)
    conn.commit()
    return len(statements)
