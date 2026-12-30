-- ============================================================================
-- Indexes for reporting, lookup, foreign keys and the review queue.
-- The last index (idx_observations_market_series_date) is the index studied in
-- the EXPLAIN ANALYZE performance comparison (scripts/perf_index_test.py).
-- ============================================================================

-- Foreign-key lookup indexes (PostgreSQL does not create these automatically).
CREATE INDEX idx_price_series_commodity_id      ON price_series (commodity_id);
CREATE INDEX idx_source_observations_series_id  ON source_observations (series_id);
CREATE INDEX idx_source_observations_batch_id   ON source_observations (import_batch_id);
CREATE INDEX idx_import_rejections_batch_id     ON import_rejections (batch_id);

-- Date range lookups used by the monthly reports.
CREATE INDEX idx_source_observations_obs_date   ON source_observations (obs_date);

-- Lookup markets by administrative area (Coverage report) and by name (Group 3 rule).
CREATE INDEX idx_markets_admin1                 ON markets (admin1);
CREATE INDEX idx_markets_market                 ON markets (market);

-- Review lookups.
CREATE INDEX idx_review_cases_observation_id    ON review_cases (observation_id);
CREATE INDEX idx_review_cases_queue             ON review_cases (priority, opened_at, case_id)
    WHERE status = 'OPEN';
CREATE INDEX idx_review_case_history_case_id    ON review_case_history (case_id);
CREATE INDEX idx_review_audit_observation_id    ON review_audit (observation_id);

-- Composite index for one market + one series over a date range
-- (Price history, Market comparison, Changes to review, Group 3 rule).
-- INCLUDE (price) allows an index-only scan when the visibility map is current.
CREATE INDEX idx_observations_market_series_date
    ON source_observations (market_id, series_id, obs_date)
    INCLUDE (price);
