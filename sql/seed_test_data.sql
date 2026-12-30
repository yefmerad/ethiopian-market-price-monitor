-- ============================================================================
-- Synthetic edge-case fixtures for the Group 3 rule (year 2030).
--
-- These rows are NOT WFP observations. Every row has
--   record_origin = 'test'  and  source_key starting with 'TEST:'.
-- They are used only in the disposable test database (see tests/conftest.py)
-- and never in the real report for 2025.
--
-- Design of the synthetic months (Rice, KG, Retail, ETB, actual):
--   2030-01  Harar 100, Diredawa 120  -> BOTH_MARKETS (different prices)
--   2030-02  Harar 150, Diredawa 150  -> BOTH_MARKETS (equal prices / tie)
--   2030-03  Harar 160 only           -> HARAR_ONLY (Diredawa missing)
--   2030-04  Diredawa 170 only        -> DIREDAWA_ONLY (Harar missing)
--   2030-05  no observation           -> NEITHER_MARKET (both missing)
--   2030-06  Harar 130 only           -> HARAR_ONLY (additional missing month)
--   2030-07  no observation           -> NEITHER_MARKET (additional missing month)
--   2030-08 .. 2030-12 no observation -> NEITHER_MARKET (no observations)
-- ============================================================================

BEGIN;

INSERT INTO price_flags (priceflag, description)
VALUES ('actual', 'Actual price recorded by WFP')
ON CONFLICT (priceflag) DO NOTHING;

INSERT INTO commodities (commodity_id, commodity, category)
VALUES (52, 'Rice', 'cereals and tubers')
ON CONFLICT (commodity_id) DO NOTHING;

INSERT INTO markets (market_id, market, countryiso3, admin1, admin2, latitude, longitude)
VALUES
    (472,  'Diredawa', 'ETH', 'Dire Dawa', 'DIRE DAWA',    9.59, 41.87),
    (3075, 'Harar',    'ETH', 'Harari',     'HARAR/HUNDENE', 9.31, 42.12)
ON CONFLICT (market_id) DO NOTHING;

INSERT INTO price_series (commodity_id, unit, pricetype, currency, priceflag)
VALUES (52, 'KG', 'Retail', 'ETB', 'actual')
ON CONFLICT (commodity_id, unit, pricetype, currency, priceflag) DO NOTHING;

INSERT INTO import_batches (status, finished_at, imported_by, prices_file, metadata)
SELECT 'COMPLETED', now(), current_user, 'sql/seed_test_data.sql',
       '{"purpose": "synthetic edge-case fixtures for the Group 3 rule (year 2030)", "record_origin": "test"}'::jsonb
WHERE NOT EXISTS (
    SELECT 1 FROM import_batches WHERE prices_file = 'sql/seed_test_data.sql'
);

INSERT INTO source_observations (source_key, obs_date, market_id, series_id, price, usdprice, import_batch_id, record_origin)
SELECT v.source_key, v.obs_date, v.market_id, ps.series_id, v.price, NULL, b.batch_id, 'test'
FROM (VALUES
    ('TEST:2030-01-15:3075:52:KG:Retail:ETB:actual', DATE '2030-01-15', 3075, 100.00),
    ('TEST:2030-01-15:472:52:KG:Retail:ETB:actual',  DATE '2030-01-15',  472, 120.00),
    ('TEST:2030-02-15:3075:52:KG:Retail:ETB:actual', DATE '2030-02-15', 3075, 150.00),
    ('TEST:2030-02-15:472:52:KG:Retail:ETB:actual',  DATE '2030-02-15',  472, 150.00),
    ('TEST:2030-03-15:3075:52:KG:Retail:ETB:actual', DATE '2030-03-15', 3075, 160.00),
    ('TEST:2030-04-15:472:52:KG:Retail:ETB:actual',  DATE '2030-04-15',  472, 170.00),
    ('TEST:2030-06-15:3075:52:KG:Retail:ETB:actual', DATE '2030-06-15', 3075, 130.00)
) AS v(source_key, obs_date, market_id, price)
JOIN price_series ps
  ON ps.commodity_id = 52 AND ps.unit = 'KG' AND ps.pricetype = 'Retail'
 AND ps.currency = 'ETB' AND ps.priceflag = 'actual'
CROSS JOIN (
    SELECT batch_id FROM import_batches
    WHERE prices_file = 'sql/seed_test_data.sql'
    ORDER BY batch_id LIMIT 1
) b
ON CONFLICT (source_key) DO NOTHING;

COMMIT;

SELECT refresh_monthly_summary();
