-- ============================================================================
-- Views used by the reports, the review workflow and the application.
-- ============================================================================

-- One row per source observation with its market, commodity and series names.
-- All report queries read observations through this view.
CREATE OR REPLACE VIEW v_price_observations AS
SELECT
    o.observation_id,
    o.source_key,
    o.obs_date,
    date_trunc('month', o.obs_date)::date AS obs_month,
    o.market_id,
    m.market,
    m.admin1,
    m.admin2,
    m.latitude,
    m.longitude,
    o.series_id,
    s.commodity_id,
    c.commodity,
    c.category,
    s.unit,
    s.pricetype,
    s.currency,
    s.priceflag,
    o.price,
    o.usdprice,
    o.import_batch_id,
    o.record_origin,
    o.created_at
FROM source_observations o
JOIN markets m       ON m.market_id = o.market_id
JOIN price_series s  ON s.series_id = o.series_id
JOIN commodities c   ON c.commodity_id = s.commodity_id;

-- The open review queue. Ordering: high priority first, then oldest case first.
CREATE OR REPLACE VIEW v_open_review_queue AS
SELECT
    row_number() OVER (
        ORDER BY CASE rc.priority WHEN 'high' THEN 0 ELSE 1 END, rc.opened_at, rc.case_id
    ) AS queue_position,
    CASE rc.priority WHEN 'high' THEN 1 ELSE 2 END AS priority_rank,
    rc.case_id,
    rc.observation_id,
    o.obs_date,
    o.obs_month,
    o.market_id,
    o.market,
    o.commodity_id,
    o.commodity,
    o.unit,
    o.pricetype,
    o.currency,
    o.priceflag,
    o.price,
    rc.priority,
    rc.status,
    rc.reason,
    rc.opened_by,
    rc.opened_at
FROM review_cases rc
JOIN v_price_observations o ON o.observation_id = rc.observation_id
WHERE rc.status = 'OPEN';

-- The latest review case for each observation that has at least one case.
-- Reports use this view to display the current case status and decision.
CREATE OR REPLACE VIEW v_latest_case_per_observation AS
SELECT DISTINCT ON (rc.observation_id)
    rc.observation_id,
    rc.case_id,
    rc.status,
    rc.decision,
    rc.priority,
    rc.opened_by,
    rc.opened_at,
    rc.resolved_by,
    rc.resolved_at,
    rc.resolution_reason
FROM review_cases rc
ORDER BY rc.observation_id, (rc.status = 'OPEN') DESC, rc.opened_at DESC, rc.case_id DESC;

-- Full review history: every OPENED / RESOLVED event with the source observation
-- and the audit record written by the trigger.
CREATE OR REPLACE VIEW v_review_history AS
SELECT
    h.history_id,
    h.case_id,
    rc.observation_id,
    o.obs_date,
    o.obs_month,
    o.market,
    o.commodity,
    o.unit,
    o.pricetype,
    o.priceflag,
    o.price,
    h.action,
    h.actor,
    h.action_at,
    h.priority,
    h.reason,
    h.decision,
    h.details,
    rc.status  AS current_case_status,
    rc.decision AS current_decision,
    ra.audit_id
FROM review_case_history h
JOIN review_cases rc        ON rc.case_id = h.case_id
JOIN v_price_observations o ON o.observation_id = rc.observation_id
LEFT JOIN review_audit ra   ON ra.case_id = h.case_id
ORDER BY h.case_id, h.history_id;
