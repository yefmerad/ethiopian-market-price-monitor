"""Database helpers: connections, small query wrappers and psql file runner."""
from __future__ import annotations

import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

import psycopg
from psycopg.rows import dict_row

from .config import DbConfig, ROOT_DIR, Settings

# SQL files applied, in order, to build a database from an empty one.
SCHEMA_SQL_FILES = [
    "schema.sql",
    "constraints.sql",
    "indexes.sql",
    "views.sql",
    "materialized_views.sql",
    "audit_trigger.sql",
    "review_workflow.sql",
    "reports.sql",
    "group3_rule.sql",
]


def connect(cfg: DbConfig, autocommit: bool = False) -> psycopg.Connection:
    """Open a PostgreSQL connection with dictionary rows."""
    return psycopg.connect(
        host=cfg.host,
        port=cfg.port,
        dbname=cfg.dbname,
        user=cfg.user,
        password=cfg.password,
        row_factory=dict_row,
        autocommit=autocommit,
        connect_timeout=10,
    )


@contextmanager
def connection(cfg: DbConfig, autocommit: bool = False) -> Iterator[psycopg.Connection]:
    conn = connect(cfg, autocommit=autocommit)
    try:
        yield conn
    finally:
        conn.close()


def fetch_all(conn: psycopg.Connection, query: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def fetch_one(conn: psycopg.Connection, query: str, params: Sequence[Any] | None = None) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchone()


def execute(conn: psycopg.Connection, query: str, params: Sequence[Any] | None = None) -> int:
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.rowcount


def find_pg_tool(name: str, settings: Settings | None = None) -> str | None:
    """Locate a PostgreSQL client tool (psql, pg_dump, pg_restore)."""
    if settings is not None and settings.pg_bin is not None:
        candidate = settings.pg_bin / name
        if candidate.exists():
            return str(candidate)
    return shutil.which(name)


def run_psql(
    cfg: DbConfig,
    *,
    sql: str | None = None,
    file: Path | None = None,
    variables: dict[str, str] | None = None,
    settings: Settings | None = None,
) -> str:
    """Run psql with ON_ERROR_STOP=1. Used to apply SQL files and DDL scripts."""
    psql = find_pg_tool("psql", settings)
    if psql is None:
        raise RuntimeError("psql was not found. Add PostgreSQL's bin directory to PATH or set PG_BIN in .env.")
    cmd = [
        psql, "-X", "-q", "-h", cfg.host, "-p", str(cfg.port), "-U", cfg.user, "-d", cfg.dbname,
        "-v", "ON_ERROR_STOP=1",
    ]
    for key, value in (variables or {}).items():
        cmd += ["-v", f"{key}={value}"]
    if sql is not None:
        cmd += ["-c", sql]
    if file is not None:
        cmd += ["-f", str(file)]
    env = os.environ.copy()
    env["PGPASSWORD"] = cfg.password
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed (exit {proc.returncode}):\n{proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def apply_schema(settings: Settings, target: DbConfig | None = None) -> None:
    """Apply every SQL file to an empty database and create the three roles."""
    cfg = target or settings.admin
    sql_dir = settings.sql_dir if hasattr(settings, "sql_dir") else ROOT_DIR / "sql"
    for filename in SCHEMA_SQL_FILES:
        run_psql(cfg, file=sql_dir / filename, settings=settings)
    run_psql(
        cfg,
        file=sql_dir / "roles.sql",
        variables={
            "importer_password": settings.importer.password,
            "analyst_password": settings.analyst.password,
            "reviewer_password": settings.reviewer.password,
        },
        settings=settings,
    )
    run_psql(cfg, sql="SELECT refresh_monthly_summary();", settings=settings)
