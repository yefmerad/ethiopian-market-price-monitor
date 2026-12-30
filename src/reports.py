"""Analyst reports: thin Python wrappers around the parameterised SQL functions.

Every user-supplied value (market id, series, dates, threshold, flags) is sent
as a bound parameter (%s). No user text is ever concatenated into SQL.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import psycopg

from . import db


class ReportInputError(ValueError):
    """Raised when the analyst selects an invalid market, series, date or value."""


@dataclass(frozen=True)
class Series:
    """One price series: commodity + unit + price type + currency (+ price flag)."""

    commodity_id: int
    unit: str
    pricetype: str
    currency: str
    priceflag: str


def _check_range(date_from: date, date_to: date) -> None:
    if date_from > date_to:
        raise ReportInputError(
            f"Invalid reporting range: start {date_from.isoformat()} is after end {date_to.isoformat()}."
        )


def list_admin_areas(conn: psycopg.Connection) -> list[str]:
    rows = db.fetch_all(
        conn,
        "SELECT DISTINCT admin1 FROM markets WHERE admin1 IS NOT NULL ORDER BY admin1",
    )
    return [r["admin1"] for r in rows]


def list_markets(conn: psycopg.Connection, admin1: str | None = None) -> list[dict[str, Any]]:
    if admin1:
        return db.fetch_all(
            conn,
            "SELECT market_id, market, admin1, admin2 FROM markets WHERE admin1 = %s ORDER BY market",
            (admin1,),
        )
    return db.fetch_all(conn, "SELECT market_id, market, admin1, admin2 FROM markets ORDER BY market")


def resolve_market(conn: psycopg.Connection, market: str | int) -> dict[str, Any]:
    """Resolve a market by source market_id or by exact market name."""
    text = str(market).strip()
    if text.isdigit():
        row = db.fetch_one(conn, "SELECT market_id, market, admin1, admin2 FROM markets WHERE market_id = %s", (int(text),))
        if row is None:
            raise ReportInputError(f"Market id {text} does not exist in the market directory.")
        return row
    rows = db.fetch_all(conn, "SELECT market_id, market, admin1, admin2 FROM markets WHERE market = %s", (text,))
    if not rows:
        raise ReportInputError(f"Market '{text}' does not exist in the market directory.")
    if len(rows) > 1:  # pragma: no cover - the current snapshot has unique names
        raise ReportInputError(f"Market name '{text}' is not unique; use its market_id instead.")
    return rows[0]


def list_series(conn: psycopg.Connection, commodity_id: int | None = None) -> list[dict[str, Any]]:
    base = """
        SELECT s.commodity_id, c.commodity, c.category, s.unit, s.pricetype, s.currency, s.priceflag,
               (SELECT count(*) FROM source_observations o WHERE o.series_id = s.series_id) AS observation_count
        FROM price_series s
        JOIN commodities c ON c.commodity_id = s.commodity_id
    """
    if commodity_id is not None:
        return db.fetch_all(conn, base + " WHERE s.commodity_id = %s ORDER BY c.commodity, s.unit, s.pricetype, s.priceflag", (commodity_id,))
    return db.fetch_all(conn, base + " ORDER BY c.commodity, s.unit, s.pricetype, s.priceflag")


def resolve_series(conn: psycopg.Connection, commodity_id: int, unit: str, pricetype: str,
                   currency: str, priceflag: str) -> Series:
    """Check that the selected series exists. The returned Series is passed as parameters."""
    row = db.fetch_one(
        conn,
        """
        SELECT s.commodity_id
        FROM price_series s
        WHERE s.commodity_id = %s AND s.unit = %s AND s.pricetype = %s
          AND s.currency = %s AND s.priceflag = %s
        """,
        (commodity_id, unit, pricetype, currency, priceflag),
    )
    if row is None:
        raise ReportInputError(
            "No price series matches commodity_id=%s, unit=%s, pricetype=%s, currency=%s, priceflag=%s. "
            "Use the 'series' command to list the available series."
            % (commodity_id, unit, pricetype, currency, priceflag)
        )
    return Series(commodity_id, unit, pricetype, currency, priceflag)


# ---------------------------------------------------------------------------
# REPORT 1 - PRICE HISTORY
# ---------------------------------------------------------------------------
def price_history(conn: psycopg.Connection, market_id: int, series: Series,
                  date_from: date, date_to: date) -> list[dict[str, Any]]:
    _check_range(date_from, date_to)
    return db.fetch_all(
        conn,
        """
        SELECT month, market, commodity, unit, pricetype, currency, priceflag, price,
               observation_count, observation_ids, case_id, case_status, case_decision
        FROM report_price_history(%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (market_id, series.commodity_id, series.unit, series.pricetype, series.currency,
         series.priceflag, date_from, date_to),
    )


# ---------------------------------------------------------------------------
# REPORT 2 - MARKET COMPARISON
# ---------------------------------------------------------------------------
def market_comparison(conn: psycopg.Connection, market1_id: int, market2_id: int, series: Series,
                      date_from: date, date_to: date) -> dict[str, Any]:
    _check_range(date_from, date_to)
    params = (market1_id, market2_id, series.commodity_id, series.unit, series.pricetype,
              series.currency, series.priceflag, date_from, date_to)
    matched = db.fetch_all(
        conn,
        """
        SELECT month, market1, market2, price_market1, price_market2, price_difference,
               market1_observation_ids, market2_observation_ids,
               market1_case_status, market1_case_decision, market2_case_status, market2_case_decision
        FROM report_market_comparison(%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        params,
    )
    excluded = db.fetch_all(
        conn,
        """
        SELECT month, market1_missing, market2_missing, reason
        FROM report_market_comparison_excluded(%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        params,
    )
    return {
        "matched": matched,
        "excluded": excluded,
        "matched_count": len(matched),
        "excluded_count": len(excluded),
        "total_months": len(matched) + len(excluded),
    }


# ---------------------------------------------------------------------------
# REPORT 3 - CHANGES TO REVIEW
# ---------------------------------------------------------------------------
DEFAULT_THRESHOLD_PCT = Decimal("10.00")


def price_changes(conn: psycopg.Connection, market_id: int, series: Series, date_from: date, date_to: date,
                  threshold_pct: Decimal = DEFAULT_THRESHOLD_PCT,
                  priceflags: list[str] | None = None) -> list[dict[str, Any]]:
    _check_range(date_from, date_to)
    if threshold_pct < 0:
        raise ReportInputError("The threshold percentage must be zero or greater.")
    flags = priceflags or [series.priceflag]
    if not flags:
        raise ReportInputError("At least one price flag must be selected.")
    return db.fetch_all(
        conn,
        """
        SELECT market, commodity, unit, pricetype, currency, priceflag,
               previous_month, current_month, previous_price, current_price,
               price_change, pct_change, direction,
               previous_observation_ids, current_observation_ids, threshold_pct
        FROM report_price_changes(%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (market_id, series.commodity_id, series.unit, series.pricetype, series.currency,
         list(flags), date_from, date_to, threshold_pct),
    )


# ---------------------------------------------------------------------------
# REPORT 4 - COVERAGE
# ---------------------------------------------------------------------------
def coverage(conn: psycopg.Connection, admin1: str, series: Series, date_from: date, date_to: date,
             priceflags: list[str] | None = None) -> list[dict[str, Any]]:
    _check_range(date_from, date_to)
    flags = priceflags or [series.priceflag]
    if not flags:
        raise ReportInputError("At least one price flag must be selected.")
    area = db.fetch_one(conn, "SELECT count(*) AS n FROM markets WHERE admin1 = %s", (admin1,))
    if area is None or area["n"] == 0:
        raise ReportInputError(
            f"Administrative area '{admin1}' has no markets. Available areas: "
            "use the 'markets' command to list them."
        )
    return db.fetch_all(
        conn,
        """
        SELECT admin1, market_id, market, priceflag, qualifying_months,
               qualifying_observations, first_month, last_month
        FROM report_coverage(%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (admin1, series.commodity_id, series.unit, series.pricetype, series.currency,
         list(flags), date_from, date_to),
    )
