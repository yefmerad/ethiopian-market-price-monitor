-- ============================================================================
-- Monthly materialized view of every price series.
--
-- Why a materialized view:
--   The monthly reports aggregate the same 66,125 observations again and again.
--   A materialized view stores the monthly summary (one row per month, market
--   and series) so reports read a small table instead of scanning every
--   observation. It is refreshed after each successful import, so it is never
--   older than the last import. Missing months are NOT stored and never become
--   zero: a month with no observation simply has no row.
-- ============================================================================

CREATE MATERIALIZED VIEW mv_monthly_price_summary AS
SELECT
    date_trunc('month', o.obs_date)::date AS month,
    o.market_id,
    m.market,
    m.admin1,
    s.commodity_id,
    c.commodity,
    c.category,
    s.unit,
    s.pricetype,
    s.currency,
    s.priceflag,
    o.record_origin,
    count(*)            AS observation_count,
    round(avg(o.price), 2) AS avg_price,
    min(o.price)        AS min_price,
    max(o.price)        AS max_price
FROM source_observations o
JOIN markets m      ON m.market_id = o.market_id
JOIN price_series s ON s.series_id = o.series_id
JOIN commodities c  ON c.commodity_id = s.commodity_id
GROUP BY
    date_trunc('month', o.obs_date)::date,
    o.market_id, m.market, m.admin1,
    s.commodity_id, c.commodity, c.category,
    s.unit, s.pricetype, s.currency, s.priceflag,
    o.record_origin
WITH NO DATA;

-- Unique index: proves that the view grain is unique (one row per month,
-- market, series and record origin). It also lets REFRESH CONCURRENTLY run.
CREATE UNIQUE INDEX uq_mv_monthly_price_summary
    ON mv_monthly_price_summary
    (month, market_id, commodity_id, unit, pricetype, currency, priceflag, record_origin);

-- Refresh function. The importer role does not own the materialized view, so it
-- refreshes the view through this SECURITY DEFINER function. A full refresh is
-- used because REFRESH ... CONCURRENTLY cannot run inside a function or a
-- transaction block. The view is small (a few thousand rows), so the short
-- ACCESS EXCLUSIVE lock costs little.
CREATE OR REPLACE FUNCTION refresh_monthly_summary()
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_started TIMESTAMPTZ := clock_timestamp();
    v_rows    BIGINT;
BEGIN
    REFRESH MATERIALIZED VIEW mv_monthly_price_summary;
    SELECT count(*) INTO v_rows FROM mv_monthly_price_summary;
    RETURN format('Refreshed mv_monthly_price_summary: %s rows in %s ms',
                  v_rows,
                  round(extract(epoch FROM clock_timestamp() - v_started) * 1000, 1));
END;
$$;

COMMENT ON MATERIALIZED VIEW mv_monthly_price_summary IS
    'Monthly price summary per market, series and record origin. Refreshed after each successful import.';
