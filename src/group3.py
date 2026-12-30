"""Group 3 rule: Monthly Rice Price Availability - Harar vs Diredawa.

Section A, Group 3: Rice, unit 1 KG (source value 'KG'), Retail, ETB, price
flag 'actual', January 2025 - December 2025, markets Harar and Diredawa.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import db
from .config import GROUP3
from .formatting import format_table

BOTH_MARKETS = "BOTH_MARKETS"
HARAR_ONLY = "HARAR_ONLY"
DIREDAWA_ONLY = "DIREDAWA_ONLY"
NEITHER_MARKET = "NEITHER_MARKET"
CLASSIFICATIONS = (BOTH_MARKETS, HARAR_ONLY, DIREDAWA_ONLY, NEITHER_MARKET)

REPORT_COLUMNS = [
    "reporting_month", "harar_price", "diredawa_price", "harar_available", "diredawa_available",
    "classification", "missing_market", "harar_observation_ids", "diredawa_observation_ids",
    "review_case_status", "review_case_decision",
]

TRACE_COLUMNS = [
    "month", "market", "observation_id", "obs_date", "price", "usdprice", "unit",
    "priceflag", "record_origin", "case_id", "case_status", "case_decision",
]


def _params(year: int, commodity_id: int, unit: str, pricetype: str, currency: str,
            priceflag: str, market1: str, market2: str) -> tuple:
    return (year, commodity_id, unit, pricetype, currency, priceflag, market1, market2)


def monthly_availability(conn: psycopg.Connection, year: int = GROUP3["year"],
                         commodity_id: int = GROUP3["commodity_id"], unit: str = GROUP3["unit"],
                         pricetype: str = GROUP3["pricetype"], currency: str = GROUP3["currency"],
                         priceflag: str = GROUP3["priceflag"], market1: str = GROUP3["market1"],
                         market2: str = GROUP3["market2"]) -> list[dict[str, Any]]:
    """Return exactly one classified row per calendar month of the selected year."""
    return db.fetch_all(
        conn,
        """
        SELECT reporting_month, harar_price, diredawa_price, harar_available, diredawa_available,
               classification, missing_market, harar_observation_ids, diredawa_observation_ids,
               review_case_id, review_case_status, review_case_decision, explanation
        FROM report_group3_monthly(%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        _params(year, commodity_id, unit, pricetype, currency, priceflag, market1, market2),
    )


def trace(conn: psycopg.Connection, year: int = GROUP3["year"],
          commodity_id: int = GROUP3["commodity_id"], unit: str = GROUP3["unit"],
          pricetype: str = GROUP3["pricetype"], currency: str = GROUP3["currency"],
          priceflag: str = GROUP3["priceflag"], market1: str = GROUP3["market1"],
          market2: str = GROUP3["market2"]) -> list[dict[str, Any]]:
    """Return the source observations behind the Group 3 report."""
    return db.fetch_all(
        conn,
        """
        SELECT month, market_id, market, observation_id, obs_date, price, usdprice, source_key,
               priceflag, pricetype, unit, currency, record_origin,
               case_id, case_status, case_decision, case_priority, case_opened_by,
               case_resolved_by, case_resolved_at, resolution_reason
        FROM report_group3_trace(%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        _params(year, commodity_id, unit, pricetype, currency, priceflag, market1, market2),
    )


def summarise(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Count rows per classification and per missing-market situation."""
    summary = {name: 0 for name in CLASSIFICATIONS}
    summary["TOTAL_MONTHS"] = len(rows)
    summary["MONTHS_WITH_MISSING_MARKET"] = 0
    summary["MONTHS_WITH_BOTH_PRICES"] = 0
    summary["MONTHS_WITH_NO_PRICE"] = 0
    for row in rows:
        summary[row["classification"]] = summary.get(row["classification"], 0) + 1
        if row["missing_market"] is not None:
            summary["MONTHS_WITH_MISSING_MARKET"] += 1
        if row["harar_available"] and row["diredawa_available"]:
            summary["MONTHS_WITH_BOTH_PRICES"] += 1
        if not row["harar_available"] and not row["diredawa_available"]:
            summary["MONTHS_WITH_NO_PRICE"] += 1
    return summary


def format_report(rows: list[dict[str, Any]]) -> str:
    return format_table(REPORT_COLUMNS, rows, null_text="NULL")


def format_trace(rows: list[dict[str, Any]]) -> str:
    return format_table(TRACE_COLUMNS, rows, null_text="NULL")


def format_explanations(rows: list[dict[str, Any]]) -> str:
    lines = []
    for row in rows:
        month = row["reporting_month"]
        label = month.strftime("%B %Y") if hasattr(month, "strftime") else str(month)
        lines.append(f"{label}: {row['classification']} - {row['explanation']}")
    return "\n".join(lines)
