"""Configuration for the Ethiopian Market Price Monitor.

Connection settings and credentials are read from environment variables or a
local `.env` file (see `.env.example`). No credential is stored in the source
code or committed to the repository.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class DbConfig:
    """Connection parameters for one PostgreSQL role and database."""

    host: str
    port: int
    dbname: str
    user: str
    password: str

    def for_db(self, dbname: str) -> "DbConfig":
        return replace(self, dbname=dbname)

    @property
    def display(self) -> str:
        return f"{self.user}@{self.host}:{self.port}/{self.dbname}"


@dataclass(frozen=True)
class Settings:
    """All connection profiles plus project paths."""

    admin: DbConfig
    importer: DbConfig
    analyst: DbConfig
    reviewer: DbConfig
    data_dir: Path
    sql_dir: Path
    test_database: str
    pg_bin: Path | None

    def with_database(self, dbname: str) -> "Settings":
        return replace(
            self,
            admin=self.admin.for_db(dbname),
            importer=self.importer.for_db(dbname),
            analyst=self.analyst.for_db(dbname),
            reviewer=self.reviewer.for_db(dbname),
        )

    def role(self, name: str) -> DbConfig:
        roles = {
            "admin": self.admin,
            "importer": self.importer,
            "analyst": self.analyst,
            "reviewer": self.reviewer,
        }
        try:
            return roles[name.lower()]
        except KeyError as exc:  # pragma: no cover - programming error
            raise ValueError(f"Unknown role '{name}'. Use admin, importer, analyst or reviewer.") from exc


def load_settings(dbname: str | None = None) -> Settings:
    """Build Settings from the environment.

    Environment variables (see .env.example):
      PGHOST, PGPORT, PGDATABASE
      PG_ADMIN_USER / PG_ADMIN_PASSWORD
      PG_IMPORTER_USER / PG_IMPORTER_PASSWORD
      PG_ANALYST_USER / PG_ANALYST_PASSWORD
      PG_REVIEWER_USER / PG_REVIEWER_PASSWORD
      PG_TEST_DATABASE (optional, default: <PGDATABASE>_test)
      PG_BIN (optional, directory that holds psql / pg_dump / pg_restore)
    """
    host = os.getenv("PGHOST", "localhost")
    port = int(os.getenv("PGPORT", "5432"))
    database = dbname or os.getenv("PGDATABASE", "ethiopian_market_price")
    pg_bin = os.getenv("PG_BIN")
    return Settings(
        admin=DbConfig(host, port, database, os.getenv("PG_ADMIN_USER", "postgres"), os.getenv("PG_ADMIN_PASSWORD", "")),
        importer=DbConfig(host, port, database, os.getenv("PG_IMPORTER_USER", "emp_importer"), os.getenv("PG_IMPORTER_PASSWORD", "")),
        analyst=DbConfig(host, port, database, os.getenv("PG_ANALYST_USER", "emp_analyst"), os.getenv("PG_ANALYST_PASSWORD", "")),
        reviewer=DbConfig(host, port, database, os.getenv("PG_REVIEWER_USER", "emp_reviewer"), os.getenv("PG_REVIEWER_PASSWORD", "")),
        data_dir=ROOT_DIR / "data",
        sql_dir=ROOT_DIR / "sql",
        test_database=os.getenv("PG_TEST_DATABASE", f"{database}_test"),
        pg_bin=Path(pg_bin) if pg_bin else None,
    )


# Group 3 assignment constants (Section A, Group 3).
GROUP3 = {
    "commodity_id": 52,       # Rice (NOT 64 = Rice (imported))
    "commodity": "Rice",
    "unit": "KG",             # source value for 1 KG (NOT '100 KG')
    "pricetype": "Retail",
    "currency": "ETB",
    "priceflag": "actual",    # only 'actual'; excludes aggregate flags
    "market1": "Harar",       # market_id 3075
    "market2": "Diredawa",    # market_id 472
    "year": 2025,
}
