"""Synthetic edge cases for the Group 3 rule (year 2030: record_origin = 'test').

Fixtures come from sql/seed_test_data.sql. They never touch the real 2025 report.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src import db, group3


@pytest.fixture
def synth(analyst_conn):
    rows = group3.monthly_availability(analyst_conn, year=2030)
    trace = group3.trace(analyst_conn, year=2030)
    return rows, trace


def _row(rows, month: int):
    matches = [r for r in rows if r["reporting_month"] == date(2030, month, 1)]
    assert len(matches) == 1
    return matches[0]


def test_synthetic_fixtures_are_marked_as_test_records(synth):
    _, trace = synth
    assert len(trace) == 7
    for r in trace:
        assert r["record_origin"] == "test"
        assert r["source_key"].startswith("TEST:")
        assert r["obs_date"].year == 2030


def test_both_markets_present(synth):
    row = _row(synth[0], 1)
    assert row["classification"] == "BOTH_MARKETS"
    assert row["harar_price"] == Decimal("100.00")
    assert row["diredawa_price"] == Decimal("120.00")
    assert row["missing_market"] is None
    assert row["harar_available"] and row["diredawa_available"]


def test_equal_price_month(synth):
    row = _row(synth[0], 2)
    assert row["classification"] == "BOTH_MARKETS"
    assert row["harar_price"] == Decimal("150.00") == row["diredawa_price"]
    assert row["missing_market"] is None


def test_harar_only_month(synth):
    row = _row(synth[0], 3)
    assert row["classification"] == "HARAR_ONLY"
    assert row["harar_price"] == Decimal("160.00")
    assert row["diredawa_price"] is None
    assert row["missing_market"] == "Diredawa"
    assert row["harar_available"] is True and row["diredawa_available"] is False
    assert row["diredawa_observation_ids"] is None


def test_diredawa_only_month(synth):
    row = _row(synth[0], 4)
    assert row["classification"] == "DIREDAWA_ONLY"
    assert row["harar_price"] is None
    assert row["diredawa_price"] == Decimal("170.00")
    assert row["missing_market"] == "Harar"
    assert row["harar_observation_ids"] is None


def test_neither_market_month_identifies_both_missing_markets(synth):
    row = _row(synth[0], 5)
    assert row["classification"] == "NEITHER_MARKET"
    assert row["harar_price"] is None and row["diredawa_price"] is None
    assert row["harar_available"] is False and row["diredawa_available"] is False
    assert row["missing_market"] == "Harar, Diredawa"
    assert "Neither Harar nor Diredawa" in row["explanation"]


def test_additional_missing_months(synth):
    rows = synth[0]
    june = _row(rows, 6)
    assert june["classification"] == "HARAR_ONLY"
    assert june["missing_market"] == "Diredawa"
    july = _row(rows, 7)
    assert july["classification"] == "NEITHER_MARKET"
    assert july["missing_market"] == "Harar, Diredawa"
    for month in range(8, 13):
        row = _row(rows, month)
        assert row["classification"] == "NEITHER_MARKET"
        assert row["harar_price"] is None and row["diredawa_price"] is None


def test_all_twelve_months_still_generated(synth):
    rows = synth[0]
    assert len(rows) == 12
    assert [r["reporting_month"] for r in rows] == [date(2030, m, 1) for m in range(1, 13)]
    summary = group3.summarise(rows)
    assert summary["TOTAL_MONTHS"] == 12
    assert summary["BOTH_MARKETS"] == 2
    assert summary["HARAR_ONLY"] == 2
    assert summary["DIREDAWA_ONLY"] == 1
    assert summary["NEITHER_MARKET"] == 7
    assert summary["MONTHS_WITH_MISSING_MARKET"] == 10
    assert summary["MONTHS_WITH_NO_PRICE"] == 7


def test_missing_prices_are_sql_null_not_zero(admin_conn):
    row = db.fetch_one(
        admin_conn,
        "SELECT harar_price, diredawa_price, harar_price IS NULL AS h_null, diredawa_price IS NULL AS d_null "
        "FROM report_group3_monthly(2030) WHERE reporting_month = DATE '2030-05-01'",
    )
    assert row == {"harar_price": None, "diredawa_price": None, "h_null": True, "d_null": True}


def test_synthetic_records_do_not_change_the_real_2025_report(analyst_conn):
    rows_2025 = group3.monthly_availability(analyst_conn, year=2025)
    summary = group3.summarise(rows_2025)
    assert summary["BOTH_MARKETS"] == 11 and summary["DIREDAWA_ONLY"] == 1
    assert summary["HARAR_ONLY"] == 0 and summary["NEITHER_MARKET"] == 0
    trace_2025 = group3.trace(analyst_conn, year=2025)
    assert len(trace_2025) == 23
    assert all(r["record_origin"] == "wfp" for r in trace_2025)
