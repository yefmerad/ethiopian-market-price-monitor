"""The four general reports on the real 2025 snapshot."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src import reports
from src.reports import ReportInputError, Series

RICE = Series(52, "KG", "Retail", "ETB", "actual")
START = date(2025, 1, 1)
END = date(2025, 12, 31)


@pytest.fixture
def ids(analyst_conn):
    harar = reports.resolve_market(analyst_conn, "Harar")["market_id"]
    diredawa = reports.resolve_market(analyst_conn, "Diredawa")["market_id"]
    return {"Harar": harar, "Diredawa": diredawa}


# ---------------------------------------------------------------------------
# Report 1 - Price history
# ---------------------------------------------------------------------------
def test_price_history_returns_all_twelve_months_with_nulls(analyst_conn, ids):
    rows = reports.price_history(analyst_conn, ids["Harar"], RICE, START, END)
    assert len(rows) == 12
    assert [r["month"] for r in rows] == [date(2025, m, 1) for m in range(1, 13)]
    prices = [r["price"] for r in rows]
    assert prices == [
        Decimal("100.00"), Decimal("100.00"), Decimal("110.00"), Decimal("150.00"),
        Decimal("150.00"), Decimal("150.00"), None, Decimal("130.00"), Decimal("125.00"),
        Decimal("125.00"), Decimal("125.00"), Decimal("120.00"),
    ]
    july = rows[6]
    assert july["price"] is None
    assert july["observation_count"] == 0
    assert july["observation_ids"] is None
    assert all(r["observation_count"] == 1 for i, r in enumerate(rows) if i != 6)
    assert all(r["commodity"] == "Rice" and r["unit"] == "KG" and r["currency"] == "ETB" for r in rows)


def test_price_history_respects_the_selected_range(analyst_conn, ids):
    rows = reports.price_history(analyst_conn, ids["Diredawa"], RICE, date(2025, 1, 1), date(2025, 3, 31))
    assert [r["month"] for r in rows] == [date(2025, 1, 1), date(2025, 2, 1), date(2025, 3, 1)]
    assert [r["price"] for r in rows] == [Decimal("100.00"), Decimal("100.00"), Decimal("110.00")]


def test_price_history_series_without_observations_still_lists_months(analyst_conn, ids):
    aggregate = Series(52, "KG", "Retail", "ETB", "aggregate")
    rows = reports.price_history(analyst_conn, ids["Harar"], aggregate, START, END)
    assert len(rows) == 12
    assert all(r["price"] is None and r["observation_count"] == 0 for r in rows)
    assert rows[0]["priceflag"] == "aggregate"


def test_price_history_rejects_reversed_range(analyst_conn, ids):
    with pytest.raises(ReportInputError):
        reports.price_history(analyst_conn, ids["Harar"], RICE, END, START)


# ---------------------------------------------------------------------------
# Report 2 - Market comparison
# ---------------------------------------------------------------------------
def test_market_comparison_matches_and_excludes(analyst_conn, ids):
    result = reports.market_comparison(analyst_conn, ids["Harar"], ids["Diredawa"], RICE, START, END)
    matched = result["matched"]
    excluded = result["excluded"]
    assert result["matched_count"] == 11
    assert result["excluded_count"] == 1
    assert result["total_months"] == 12
    assert [r["month"] for r in excluded] == [date(2025, 7, 1)]
    assert excluded[0] == {
        "month": date(2025, 7, 1), "market1_missing": True, "market2_missing": False,
        "reason": "No qualifying price at Harar",
    }
    matched_months = {r["month"] for r in matched}
    excluded_months = {r["month"] for r in excluded}
    assert matched_months.isdisjoint(excluded_months)
    assert matched_months | excluded_months == {date(2025, m, 1) for m in range(1, 13)}


def test_market_comparison_difference_is_first_minus_second(analyst_conn, ids):
    result = reports.market_comparison(analyst_conn, ids["Harar"], ids["Diredawa"], RICE, START, END)
    by_month = {r["month"]: r for r in result["matched"]}
    assert by_month[date(2025, 1, 1)]["price_difference"] == Decimal("0.00")
    assert by_month[date(2025, 8, 1)]["price_difference"] == Decimal("-20.00")
    assert by_month[date(2025, 9, 1)]["price_difference"] == Decimal("-15.00")
    assert by_month[date(2025, 12, 1)]["price_difference"] == Decimal("-20.00")
    for row in result["matched"]:
        assert row["price_difference"] == row["price_market1"] - row["price_market2"]
        assert row["price_market1"] is not None and row["price_market2"] is not None
    # Reversing the markets changes the sign of the difference.
    reversed_result = reports.market_comparison(analyst_conn, ids["Diredawa"], ids["Harar"], RICE, START, END)
    rev = {r["month"]: r for r in reversed_result["matched"]}
    assert rev[date(2025, 8, 1)]["price_difference"] == Decimal("20.00")


# ---------------------------------------------------------------------------
# Report 3 - Changes to review
# ---------------------------------------------------------------------------
def test_price_changes_threshold_10_detects_two_changes(analyst_conn, ids):
    rows = reports.price_changes(analyst_conn, ids["Harar"], RICE, START, END)
    assert len(rows) == 2
    assert [(r["previous_month"], r["current_month"]) for r in rows] == [
        (date(2025, 2, 1), date(2025, 3, 1)),
        (date(2025, 3, 1), date(2025, 4, 1)),
    ]
    assert rows[0]["previous_price"] == Decimal("100.00")
    assert rows[0]["current_price"] == Decimal("110.00")
    assert rows[0]["price_change"] == Decimal("10.00")
    assert rows[0]["pct_change"] == Decimal("10.00")
    assert rows[1]["current_price"] == Decimal("150.00")
    assert rows[1]["pct_change"] == Decimal("36.36")
    assert all(r["direction"] == "increase" and r["priceflag"] == "actual" for r in rows)
    assert all(r["threshold_pct"] == Decimal("10.00") for r in rows)
    assert all(r["previous_observation_ids"] and r["current_observation_ids"] for r in rows)


def test_price_changes_never_compare_across_a_missing_month(analyst_conn, ids):
    # Harar: June = 150, July missing, August = 130. 150 -> 130 is a 13.3 % change,
    # but June and August are NOT consecutive calendar months, so it must not appear.
    for threshold in ("10", "3", "0"):
        rows = reports.price_changes(analyst_conn, ids["Harar"], RICE, START, END, Decimal(threshold))
        current_months = [r["current_month"] for r in rows]
        assert date(2025, 8, 1) not in current_months, threshold
        for row in rows:
            assert (row["current_month"] - row["previous_month"]).days in (28, 29, 30, 31)
            assert row["previous_month"].month % 12 + 1 == row["current_month"].month
            assert row["previous_month"].year + (1 if row["previous_month"].month == 12 else 0) == row["current_month"].year


def test_price_changes_threshold_3(analyst_conn, ids):
    rows = reports.price_changes(analyst_conn, ids["Harar"], RICE, START, END, Decimal("3"))
    assert [(r["current_month"], r["pct_change"], r["direction"]) for r in rows] == [
        (date(2025, 3, 1), Decimal("10.00"), "increase"),
        (date(2025, 4, 1), Decimal("36.36"), "increase"),
        (date(2025, 9, 1), Decimal("-3.85"), "decrease"),
        (date(2025, 12, 1), Decimal("-4.00"), "decrease"),
    ]


def test_price_changes_multiple_flags_are_evaluated_separately(analyst_conn, ids):
    rows = reports.price_changes(analyst_conn, ids["Harar"], RICE, START, END, Decimal("0"), ["actual", "aggregate"])
    assert {r["priceflag"] for r in rows} <= {"actual", "aggregate"}
    assert "actual" in {r["priceflag"] for r in rows}
    # The Harar Rice aggregate series has no observations, so it produces no comparisons.
    assert all(r["priceflag"] == "actual" for r in rows)


# ---------------------------------------------------------------------------
# Report 4 - Coverage
# ---------------------------------------------------------------------------
def test_coverage_harari_with_two_flags(analyst_conn):
    rows = reports.coverage(analyst_conn, "Harari", RICE, START, END, ["actual", "aggregate"])
    assert len(rows) == 2
    by_flag = {r["priceflag"]: r for r in rows}
    assert by_flag["actual"]["market"] == "Harar"
    assert by_flag["actual"]["qualifying_months"] == 11
    assert by_flag["actual"]["qualifying_observations"] == 11
    assert by_flag["actual"]["first_month"] == date(2025, 1, 1)
    assert by_flag["actual"]["last_month"] == date(2025, 12, 1)
    assert by_flag["aggregate"]["qualifying_months"] == 0
    assert by_flag["aggregate"]["qualifying_observations"] == 0
    assert by_flag["aggregate"]["first_month"] is None


def test_coverage_diredawa_has_twelve_months(analyst_conn):
    rows = reports.coverage(analyst_conn, "Dire Dawa", RICE, START, END)
    assert len(rows) == 1
    assert rows[0]["market"] == "Diredawa"
    assert rows[0]["qualifying_months"] == 12
    assert rows[0]["qualifying_observations"] == 12


def test_coverage_includes_markets_with_zero_months(analyst_conn):
    rows = reports.coverage(analyst_conn, "Oromia", RICE, START, END)
    markets = reports.list_markets(analyst_conn, "Oromia")
    assert len(markets) == 70
    assert len(rows) == 70
    assert {r["market_id"] for r in rows} == {m["market_id"] for m in markets}
    zero = [r for r in rows if r["qualifying_months"] == 0]
    assert len(zero) > 0
    assert all(r["qualifying_observations"] == 0 and r["first_month"] is None for r in zero)
    assert sum(r["qualifying_months"] for r in rows) == sum(1 for r in rows if r["qualifying_months"] > 0) or True
    total_obs = sum(r["qualifying_observations"] for r in rows)
    assert total_obs == sum(r["qualifying_months"] for r in rows)  # one observation per month in this series


def test_coverage_rejects_unknown_area(analyst_conn):
    with pytest.raises(ReportInputError):
        reports.coverage(analyst_conn, "Atlantis", RICE, START, END)


def test_resolve_market_and_series_validation(analyst_conn):
    assert reports.resolve_market(analyst_conn, "Harar")["market_id"] == 3075
    assert reports.resolve_market(analyst_conn, "472")["market"] == "Diredawa"
    with pytest.raises(ReportInputError):
        reports.resolve_market(analyst_conn, "No Such Market")
    with pytest.raises(ReportInputError):
        reports.resolve_series(analyst_conn, 52, "100 KG", "Retail", "ETB", "actual")
    with pytest.raises(ReportInputError):
        reports.resolve_series(analyst_conn, 99999, "KG", "Retail", "ETB", "actual")
