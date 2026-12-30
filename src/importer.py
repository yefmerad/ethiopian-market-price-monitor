"""Repeatable, validated CSV import for the WFP snapshot.

The import is idempotent:
  * accepted observations are inserted with ON CONFLICT (source_key) DO NOTHING,
  * markets are inserted with ON CONFLICT (market_id) DO NOTHING,
  * existing observations, review cases, review history and audit records are
    never updated or deleted,
  * every run is recorded in import_batches; rejected rows are recorded in
    import_rejections with the original record and the rejection reason,
  * the monthly materialized view is refreshed after a successful import.

The whole import (batch log, rows, rejections, refresh) runs in one transaction.
If anything fails, the transaction rolls back and a FAILED batch row is logged.
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import db
from .config import ROOT_DIR, DbConfig
from .validation import RowRejected, validate_market_row, validate_observation_row

DEFAULT_PRICES_FILE = ROOT_DIR / "data" / "wfp_food_prices_eth.csv"
DEFAULT_MARKETS_FILE = ROOT_DIR / "data" / "wfp_markets_eth.csv"


@dataclass
class Rejection:
    source_file: str
    line_number: int | None
    reason: str
    record: dict[str, Any]


@dataclass
class ImportReport:
    batch_id: int | None = None
    status: str = "RUNNING"
    prices_file: str = ""
    markets_file: str = ""
    prices_sha256: str = ""
    markets_sha256: str = ""
    rows_read_prices: int = 0
    rows_read_markets: int = 0
    markets_inserted: int = 0
    markets_skipped: int = 0
    markets_rejected: int = 0
    observations_inserted: int = 0
    observations_duplicate: int = 0
    observations_rejected: int = 0
    duplicates_already_present: int = 0
    duplicates_within_file: int = 0
    rejections: list[Rejection] = field(default_factory=list)
    mv_refresh: str = ""
    duration_s: float = 0.0

    def summary(self) -> str:
        lines = [
            f"Import batch      : {self.batch_id} ({self.status})",
            f"Markets file      : {self.markets_file}",
            f"Markets SHA-256   : {self.markets_sha256}",
            f"Prices file       : {self.prices_file}",
            f"Prices SHA-256    : {self.prices_sha256}",
            f"Markets read      : {self.rows_read_markets}",
            f"  inserted        : {self.markets_inserted}",
            f"  already present : {self.markets_skipped}",
            f"  rejected        : {self.markets_rejected}",
            f"Prices read       : {self.rows_read_prices}",
            f"  inserted        : {self.observations_inserted}",
            f"  duplicates skipped: {self.observations_duplicate} "
            f"(already in database: {self.duplicates_already_present}, "
            f"repeated inside the file: {self.duplicates_within_file})",
            f"  rejected        : {self.observations_rejected}",
            f"Materialized view : {self.mv_refresh}",
            f"Duration          : {self.duration_s:.2f} s",
        ]
        return "\n".join(lines)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(path: Path):
    """Yield (line_number, row_dict). Line numbers count the header as line 1."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for line_number, row in enumerate(reader, start=2):
            clean = {("" if k is None else k): ("" if v is None else v) for k, v in row.items()}
            yield line_number, clean


class Importer:
    """Validated, idempotent import of the WFP market and price files."""

    def __init__(self, cfg: DbConfig, prices_path: Path | None = None, markets_path: Path | None = None,
                 metadata: dict[str, Any] | None = None) -> None:
        self.cfg = cfg
        self.prices_path = Path(prices_path) if prices_path else DEFAULT_PRICES_FILE
        self.markets_path = Path(markets_path) if markets_path else DEFAULT_MARKETS_FILE
        self.metadata = metadata or {}

    # -- helper SQL ---------------------------------------------------------
    def _record_rejection(self, cur: psycopg.Cursor, batch_id: int, rejection: Rejection) -> None:
        cur.execute(
            """
            INSERT INTO import_rejections (batch_id, source_file, line_number, record, reason)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (batch_id, rejection.source_file, rejection.line_number, Jsonb(rejection.record), rejection.reason),
        )

    def _ensure_series(self, cur: psycopg.Cursor, obs: dict, caches: dict) -> int:
        key_c = obs["commodity_id"]
        if key_c in caches["commodities"]:
            name, category = caches["commodities"][key_c]
            if name != obs["commodity"] or category != obs["category"]:
                raise RowRejected(
                    f"commodity_id {key_c} is already registered as '{name}' ({category}); "
                    f"the row says '{obs['commodity']}' ({obs['category']})"
                )
        else:
            cur.execute(
                """
                INSERT INTO commodities (commodity_id, commodity, category)
                VALUES (%s, %s, %s)
                ON CONFLICT (commodity_id) DO NOTHING
                """,
                (key_c, obs["commodity"], obs["category"]),
            )
            caches["commodities"][key_c] = (obs["commodity"], obs["category"])

        flag = obs["priceflag"]
        if flag not in caches["flags"]:
            cur.execute(
                "INSERT INTO price_flags (priceflag) VALUES (%s) ON CONFLICT (priceflag) DO NOTHING",
                (flag,),
            )
            caches["flags"].add(flag)

        series_key = (obs["commodity_id"], obs["unit"], obs["pricetype"], obs["currency"], obs["priceflag"])
        series_id = caches["series"].get(series_key)
        if series_id is None:
            cur.execute(
                """
                INSERT INTO price_series (commodity_id, unit, pricetype, currency, priceflag)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (commodity_id, unit, pricetype, currency, priceflag) DO NOTHING
                """,
                series_key,
            )
            cur.execute(
                """
                SELECT series_id FROM price_series
                WHERE commodity_id = %s AND unit = %s AND pricetype = %s
                  AND currency = %s AND priceflag = %s
                """,
                series_key,
            )
            series_id = cur.fetchone()["series_id"]
            caches["series"][series_key] = series_id
        return series_id

    # -- import steps -------------------------------------------------------
    def _import_markets(self, cur: psycopg.Cursor, batch_id: int, report: ImportReport) -> dict[int, str]:
        for line_number, row in _read_csv(self.markets_path):
            report.rows_read_markets += 1
            try:
                market = validate_market_row(row)
            except RowRejected as exc:
                report.markets_rejected += 1
                rejection = Rejection(self.markets_path.name, line_number, str(exc), row)
                report.rejections.append(rejection)
                self._record_rejection(cur, batch_id, rejection)
                continue
            cur.execute(
                """
                INSERT INTO markets (market_id, market, countryiso3, admin1, admin2, latitude, longitude)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (market_id) DO NOTHING
                """,
                (market["market_id"], market["market"], market["countryiso3"], market["admin1"],
                 market["admin2"], market["latitude"], market["longitude"]),
            )
            if cur.rowcount == 1:
                report.markets_inserted += 1
            else:
                report.markets_skipped += 1

        cur.execute("SELECT market_id, market FROM markets")
        return {r["market_id"]: r["market"] for r in cur.fetchall()}

    def _import_observations(self, cur: psycopg.Cursor, batch_id: int, report: ImportReport,
                             known_markets: dict[int, str]) -> None:
        cur.execute("SELECT series_id, commodity_id, unit, pricetype, currency, priceflag FROM price_series")
        series_cache = {
            (r["commodity_id"], r["unit"], r["pricetype"], r["currency"], r["priceflag"]): r["series_id"]
            for r in cur.fetchall()
        }
        cur.execute("SELECT commodity_id, commodity, category FROM commodities")
        commodity_cache = {r["commodity_id"]: (r["commodity"], r["category"]) for r in cur.fetchall()}
        cur.execute("SELECT priceflag FROM price_flags")
        flag_cache = {r["priceflag"] for r in cur.fetchall()}
        caches = {"series": series_cache, "commodities": commodity_cache, "flags": flag_cache}

        cur.execute(
            """
            CREATE TEMP TABLE staging_observations (
                source_key TEXT,
                obs_date   DATE,
                market_id  INTEGER,
                series_id  INTEGER,
                price      NUMERIC(12,2),
                usdprice   NUMERIC(12,4)
            ) ON COMMIT DROP
            """
        )

        # Pass 1: validate every row, resolve its series and keep rejected records.
        # (category and commodity rows are created with ordinary statements, so
        # this pass must finish before the COPY starts.)
        staged_rows: list[tuple] = []
        for line_number, row in _read_csv(self.prices_path):
            report.rows_read_prices += 1
            try:
                obs = validate_observation_row(row, known_markets)
                series_id = self._ensure_series(cur, obs, caches)
            except RowRejected as exc:
                report.observations_rejected += 1
                rejection = Rejection(self.prices_path.name, line_number, str(exc), row)
                report.rejections.append(rejection)
                self._record_rejection(cur, batch_id, rejection)
                continue
            staged_rows.append((
                obs["source_key"], obs["obs_date"], obs["market_id"], series_id,
                obs["price"], obs["usdprice"],
            ))

        # Pass 2: bulk load the accepted rows into a transaction-local staging table.
        copy_sql = "COPY staging_observations (source_key, obs_date, market_id, series_id, price, usdprice) FROM STDIN"
        with cur.copy(copy_sql) as copy:
            for staged_row in staged_rows:
                copy.write_row(staged_row)
        staged = len(staged_rows)

        # Duplicates already in the database before this import.
        cur.execute(
            """
            SELECT count(*) AS n
            FROM staging_observations s
            WHERE EXISTS (SELECT 1 FROM source_observations o WHERE o.source_key = s.source_key)
            """
        )
        already_present = cur.fetchone()["n"]

        cur.execute(
            """
            INSERT INTO source_observations
                (source_key, obs_date, market_id, series_id, price, usdprice, import_batch_id, record_origin)
            SELECT s.source_key, s.obs_date, s.market_id, s.series_id, s.price, s.usdprice, %s, 'wfp'
            FROM staging_observations s
            ON CONFLICT (source_key) DO NOTHING
            """,
            (batch_id,),
        )
        inserted = cur.rowcount
        duplicates = staged - inserted

        report.observations_inserted = inserted
        report.observations_duplicate = duplicates
        report.duplicates_already_present = already_present
        report.duplicates_within_file = duplicates - already_present

    # -- main entry point ---------------------------------------------------
    def run(self) -> ImportReport:
        started = time.perf_counter()
        report = ImportReport(prices_file=self.prices_path.name, markets_file=self.markets_path.name)
        for path in (self.prices_path, self.markets_path):
            if not path.exists():
                raise FileNotFoundError(f"Source file not found: {path}")

        report.prices_sha256 = file_sha256(self.prices_path)
        report.markets_sha256 = file_sha256(self.markets_path)
        metadata = {
            "data_source": "WFP Price Database (Ethiopia) via HDX",
            "snapshot": "2026-11-28",
            "importer": "src.importer",
            "run_started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **self.metadata,
        }

        with db.connection(self.cfg) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO import_batches
                            (prices_file, prices_sha256, markets_file, markets_sha256, imported_by, metadata)
                        VALUES (%s, %s, %s, %s, current_user, %s)
                        RETURNING batch_id
                        """,
                        (self.prices_path.name, report.prices_sha256, self.markets_path.name,
                         report.markets_sha256, Jsonb(metadata)),
                    )
                    batch_id = cur.fetchone()["batch_id"]
                    report.batch_id = batch_id

                    known_markets = self._import_markets(cur, batch_id, report)
                    self._import_observations(cur, batch_id, report, known_markets)

                    report.duration_s = time.perf_counter() - started
                    cur.execute(
                        """
                        UPDATE import_batches
                        SET status = 'COMPLETED',
                            finished_at = now(),
                            rows_read_prices = %s,
                            rows_read_markets = %s,
                            markets_inserted = %s,
                            markets_skipped = %s,
                            markets_rejected = %s,
                            observations_inserted = %s,
                            observations_duplicate = %s,
                            observations_rejected = %s
                        WHERE batch_id = %s
                        """,
                        (report.rows_read_prices, report.rows_read_markets, report.markets_inserted,
                         report.markets_skipped, report.markets_rejected, report.observations_inserted,
                         report.observations_duplicate, report.observations_rejected, batch_id),
                    )
                    cur.execute("SELECT refresh_monthly_summary() AS message")
                    report.mv_refresh = cur.fetchone()["message"]
                conn.commit()
                report.status = "COMPLETED"
            except Exception as exc:
                conn.rollback()
                # Best effort: log the failed run in a separate transaction.
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO import_batches
                                (status, finished_at, imported_by, prices_file, prices_sha256,
                                 markets_file, markets_sha256, error_message, metadata)
                            VALUES ('FAILED', now(), current_user, %s, %s, %s, %s, %s, %s)
                            """,
                            (self.prices_path.name, report.prices_sha256, self.markets_path.name,
                             report.markets_sha256, str(exc)[:2000], Jsonb(metadata)),
                        )
                    conn.commit()
                except Exception:
                    conn.rollback()
                raise
        return report


def run_import(cfg: DbConfig, prices_path: Path | None = None, markets_path: Path | None = None,
               metadata: dict[str, Any] | None = None) -> ImportReport:
    """Convenience wrapper around Importer(cfg, ...).run()."""
    return Importer(cfg, prices_path=prices_path, markets_path=markets_path, metadata=metadata).run()
