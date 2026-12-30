"""Create (or reset) the project database, apply every SQL file and create the roles.

Usage:
    python scripts/setup_db.py            # reset the database in PGDATABASE
    python scripts/setup_db.py --keep     # keep existing data, only apply missing objects

The administrator connection (PG_ADMIN_USER / PG_ADMIN_PASSWORD) is used.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import db  # noqa: E402
from src.config import load_settings  # noqa: E402


def ensure_identifier(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise SystemExit(f"Invalid database name in .env: {name!r}")
    return name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="do not drop the database; only create it if missing")
    args = parser.parse_args()

    settings = load_settings()
    admin = settings.admin
    dbname = ensure_identifier(admin.dbname)
    maintenance = admin.for_db("postgres")

    if args.keep:
        exists = db.run_psql(
            maintenance,
            sql=f"SELECT 1 FROM pg_database WHERE datname = '{dbname}';",
            settings=settings,
        ).strip()
        if "1" not in exists:
            db.run_psql(maintenance, sql=f'CREATE DATABASE "{dbname}";', settings=settings)
    else:
        print(f"Resetting database '{dbname}' on {admin.host}:{admin.port} as {admin.user}")
        db.run_psql(maintenance, sql=f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE);', settings=settings)
        db.run_psql(maintenance, sql=f'CREATE DATABASE "{dbname}";', settings=settings)

    db.apply_schema(settings, admin)
    print("Database schema, constraints, indexes, views, materialized view, functions and roles are ready.")
    print("Next step: python -m src.main import")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
