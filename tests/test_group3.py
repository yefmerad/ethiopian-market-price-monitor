"""Group 3 rule on the real 2025 WFP snapshot."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src import group3


@pytest.fixture
def g3(analyst_conn):
    rows = group3.monthly_availability(analyst_conn, year=2025)
    trace = group3.trace(analyst_conn, year=2025)
    return rows, trace


def _row(rows, month: int):
    matches = [r for r in rows if r["reporting_month"] == date(2025, month, 1)]
    assert len(matches) == 1
    return matches[0]


def test_twelve_months_are_generated_in_order(g3):
    rows, _ = g3
    assert len(rows) == 12
    assert [r["reporting_month"] for r in rows] == [date(2025, m, 1) for m in range(1, 13)]
    assert all(r["classification"] in group3.CLASSIFICATIONS for r in rows)


def test_classification_summary(g3):
    rows, _ = g3
    summary = group3.summarise(rows)
    assert summary["TOTAL_MONTHS"] == 12
    assert summary["BOTH_MARKETS"] == 11
    assert summary["HARAR_ONLY"] == 0
    assert summary["DIREDAWA_ONLY"] == 1
    assert summary["NEITHER_MARKET"] == 0
    assert summary["MONTHS_WITH_MISSING_MARKET"] == 1
    assert summary["MONTHS_WITH_BOTH_PRICES"] == 11


def test_july_2025_is_diredawa_only_with_harar_missing(g3):
    rows, _ = g3
    july = _row(rows, 7)
    assert july["harar_price"] is None
    assert july["harar_price"] != 0
    assert july["diredawa_price"] == Decimal("150.00")
    assert july["harar_available"] is False
    assert july["diredawa_available"] is True
    assert july["classification"] == "DIREDAWA_ONLY"
    assert july["missing_market"] == "Harar"
    assert july["harar_observation_ids"] is None
    assert july["diredawa_observation_ids"] is not None
    assert "Diredawa has a qualifying price" in july["explanation"]
    assert "Harar has no qualifying price" in july["explanation"]


def test_both_markets_months_have_no_missing_market(g3):
    rows, _ = g3
    expected = {
        1: (Decimal("100.00"), Decimal("100.00")),
        2: (Decimal("100.00"), Decimal("100.00")),
        3: (Decimal("110.00"), Decimal("110.00")),
        4: (Decimal("150.00"), Decimal("150.00")),
        5: (Decimal("150.00"), Decimal("150.00")),
        6: (Decimal("150.00"), Decimal("150.00")),
        8: (Decimal("130.00"), Decimal("150.00")),
        9: (Decimal("125.00"), Decimal("140.00")),
        10: (Decimal("125.00"), Decimal("140.00")),
        11: (Decimal("125.00"), Decimal("140.00")),
        12: (Decimal("120.00"), Decimal("140.00")),
    }
    for month, (harar, diredawa) in expected.items():
        row = _row(rows, month)
        assert row["classification"] == "BOTH_MARKETS", month
        assert row["missing_market"] is None, month
        assert row["harar_price"] == harar and row["diredawa_price"] == diredawa, month
        assert row["harar_available"] is True and row["diredawa_available"] is True
        assert row["harar_observation_ids"] and row["diredawa_observation_ids"]


def test_equal_price_months_are_both_markets_with_zero_difference(g3):
    rows, _ = g3
    for month in (1, 2, 3, 4, 5, 6):
        row = _row(rows, month)
        assert row["harar_price"] == row["diredawa_price"]
        assert row["classification"] == "BOTH_MARKETS"
        assert row["missing_market"] is None


def test_observation_ids_in_report_match_trace(g3):
    rows, trace = g3
    report_ids = set()
    for row in rows:
        for key in ("harar_observation_ids", "diredawa_observation_ids"):
            if row[key]:
                report_ids.update(int(x) for x in row[key].split(","))
    trace_ids = {r["observation_id"] for r in trace}
    assert report_ids == trace_ids
    assert len(trace) == 23


def test_trace_rows_match_the_group3_filter(g3):
    _, trace = g3
    assert len(trace) == 23
    assert sum(1 for r in trace if r["market"] == "Harar") == 11
    assert sum(1 for r in trace if r["market"] == "Diredawa") == 12
    for r in trace:
        assert r["record_origin"] == "wfp"
        assert r["source_key"].startswith("wfp:")
        assert r["market"] in ("Harar", "Diredawa")
        assert r["unit"] == "KG"
        assert r["currency"] == "ETB"
        assert r["priceflag"] == "actual"
        assert r["pricetype"] == "Retail"
        assert r["price"] > 0
        assert r["obs_date"].year == 2025
        assert r["month"] == date(2025, r["obs_date"].month, 1)
    # Rice only, never Rice (imported) or another unit.
    observed_ids = [r["observation_id"] for r in trace]
    assert len(set(observed_ids)) == 23


def test_harar_has_no_july_2025_observation(analyst_conn):
    row = group3.monthly_availability(analyst_conn, year=2025)[6]
    assert row["reporting_month"] == date(2025, 7, 1)
    assert row["harar_observation_ids"] is None
    assert row["diredawa_observation_ids"] == "52000"


def test_real_report_excludes_synthetic_records(analyst_conn):
    trace = group3.trace(analyst_conn, year=2025)
    assert all(r["record_origin"] == "wfp" for r in trace)
    assert all(r["month"].year == 2025 for r in trace)
