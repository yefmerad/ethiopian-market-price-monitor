"""Monthly materialized view: content, grain and refresh after new data."""
from __future__ import annotations

from decimal import Decimal

from src import db


def test_materialized_view_row_matches_source_observations(analyst_conn):
    row = db.fetch_one(
        analyst_conn,
        """
        SELECT month, market, commodity, unit, pricetype, currency, priceflag, record_origin,
               observation_count, avg_price, min_price, max_price
        FROM mv_monthly_price_summary
        WHERE market_id = 3075 AND commodity_id = 52 AND unit = 'KG' AND pricetype = 'Retail'
          AND currency = 'ETB' AND priceflag = 'actual' AND record_origin = 'wfp'
          AND month = DATE '2025-01-01'
        """,
    )
    assert row is not None
    assert row["observation_count"] == 1
    assert row["avg_price"] == Decimal("100.00")
    assert row["min_price"] == Decimal("100.00")
    assert row["max_price"] == Decimal("100.00")
    assert row["market"] == "Harar" and row["commodity"] == "Rice"


def test_materialized_view_grain_is_unique_and_totals_match(analyst_conn):
    totals = db.fetch_one(
        analyst_conn,
        """
        SELECT (SELECT sum(observation_count) FROM mv_monthly_price_summary) AS mv_total,
               (SELECT count(*) FROM source_observations) AS source_total,
               (SELECT count(*) FROM mv_monthly_price_summary) AS mv_rows,
               (SELECT count(*) FROM (
                    SELECT DISTINCT month, market_id, commodity_id, unit, pricetype, currency, priceflag, record_origin
                    FROM mv_monthly_price_summary) k) AS distinct_keys
        """,
    )
    assert totals["mv_total"] == totals["source_total"]
    assert totals["mv_rows"] == totals["distinct_keys"]


def test_materialized_view_has_no_rows_for_missing_months(analyst_conn):
    # Harar Rice 2025-07 has no observation, so the view has no row (not a zero row).
    row = db.fetch_one(
        analyst_conn,
        "SELECT count(*) AS n FROM mv_monthly_price_summary "
        "WHERE market_id = 3075 AND commodity_id = 52 AND unit = 'KG' AND pricetype = 'Retail' "
        "AND currency = 'ETB' AND priceflag = 'actual' AND record_origin = 'wfp' AND month = DATE '2025-07-01'",
    )
    assert row["n"] == 0


def test_refresh_after_new_observation(test_settings, admin_conn, analyst_conn, importer_conn):
    test_key = "TEST:2031-06-15:3075:52:KG:Retail:ETB:actual"
    series_id = db.fetch_one(
        importer_conn,
        "SELECT series_id FROM price_series WHERE commodity_id = 52 AND unit = 'KG' AND pricetype = 'Retail' "
        "AND currency = 'ETB' AND priceflag = 'actual'",
    )["series_id"]
    batch_id = db.fetch_one(importer_conn, "SELECT min(batch_id) AS b FROM import_batches")["b"]

    def mv_row():
        return db.fetch_one(
            analyst_conn,
            "SELECT observation_count, avg_price, min_price, max_price FROM mv_monthly_price_summary "
            "WHERE month = DATE '2031-06-01' AND market_id = 3075 AND commodity_id = 52 AND unit = 'KG' "
            "AND pricetype = 'Retail' AND currency = 'ETB' AND priceflag = 'actual' AND record_origin = 'test'",
        )

    assert mv_row() is None
    try:
        importer_conn.execute(
            """
            INSERT INTO source_observations (source_key, obs_date, market_id, series_id, price, import_batch_id, record_origin)
            VALUES (%s, DATE '2031-06-15', 3075, %s, 55.00, %s, 'test')
            """,
            (test_key, series_id, batch_id),
        )
        # Without a refresh the view is unchanged (it is a materialized view).
        assert mv_row() is None
        message = db.fetch_one(importer_conn, "SELECT refresh_monthly_summary() AS m")["m"]
        assert "Refreshed mv_monthly_price_summary" in message
        row = mv_row()
        assert row is not None
        assert row["observation_count"] == 1
        assert row["avg_price"] == Decimal("55.00")
        assert row["min_price"] == Decimal("55.00") and row["max_price"] == Decimal("55.00")
    finally:
        admin_conn.execute("DELETE FROM source_observations WHERE source_key = %s", (test_key,))
        db.fetch_one(importer_conn, "SELECT refresh_monthly_summary() AS m")
    assert mv_row() is None
