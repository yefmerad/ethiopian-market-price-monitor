-- ============================================================================
-- GROUP 3 RULE - Monthly Rice Price Availability: Harar vs Diredawa
--
-- Assignment: Section A, Group 3
--   Commodity: Rice (commodity_id 52, NOT 'Rice (imported)')
--   Unit: 1 KG (stored as 'KG' in the source file, NOT '100 KG')
--   Markets: Harar (market_id 3075) and Diredawa (market_id 472)
--   Price type: Retail, Currency: ETB, Price flag: actual, Year: 2025
--
-- For every calendar month of the selected year (all 12 months are generated
-- with a recursive CTE, even when no observation exists) the report returns:
--   * Harar price and Diredawa price (NULL when missing - never zero),
--   * availability of each market,
--   * one classification:
--       BOTH_MARKETS   both markets have a qualifying price
--       HARAR_ONLY     only Harar has a qualifying price
--       DIREDAWA_ONLY  only Diredawa has a qualifying price
--       NEITHER_MARKET neither market has a qualifying price
--   * the missing market name:
--       Harar, Diredawa, 'Harar, Diredawa' (both missing), or NULL (both present),
--   * the source observation IDs behind each price (traceability),
--   * the current review case status and decision where a case exists,
--   * a plain-language explanation.
--
-- This function extends Report 1 (Price History) to the two assigned markets.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_group3_monthly(
    p_year          INTEGER DEFAULT 2025,
    p_commodity_id  INTEGER DEFAULT 52,
    p_unit          TEXT    DEFAULT 'KG',
    p_pricetype     TEXT    DEFAULT 'Retail',
    p_currency      TEXT    DEFAULT 'ETB',
    p_priceflag     TEXT    DEFAULT 'actual',
    p_market1       TEXT    DEFAULT 'Harar',
    p_market2       TEXT    DEFAULT 'Diredawa'
)
RETURNS TABLE (
    reporting_month          DATE,
    harar_price              NUMERIC(12,2),
    diredawa_price           NUMERIC(12,2),
    harar_available          BOOLEAN,
    diredawa_available       BOOLEAN,
    classification           TEXT,
    missing_market           TEXT,
    harar_observation_ids    TEXT,
    diredawa_observation_ids TEXT,
    review_case_id           BIGINT,
    review_case_status       TEXT,
    review_case_decision     TEXT,
    explanation              TEXT
)
LANGUAGE plpgsql
STABLE
AS $$
BEGIN
    IF p_year IS NULL OR p_year < 1900 OR p_year > 2200 THEN
        RAISE EXCEPTION 'Invalid reporting year %', p_year USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH RECURSIVE months AS (
        SELECT make_date(p_year, 1, 1) AS month
        UNION ALL
        SELECT (month + INTERVAL '1 month')::date
        FROM months
        WHERE (month + INTERVAL '1 month')::date <= make_date(p_year, 12, 1)
    ),
    params AS (
        SELECT ps.series_id,
               m1.market_id AS market1_id, m1.market AS market1,
               m2.market_id AS market2_id, m2.market AS market2
        FROM price_series ps
        JOIN markets m1 ON m1.market = p_market1
        JOIN markets m2 ON m2.market = p_market2
        WHERE ps.commodity_id = p_commodity_id
          AND ps.unit = p_unit
          AND ps.pricetype = p_pricetype
          AND ps.currency = p_currency
          AND ps.priceflag = p_priceflag
    ),
    qualified AS (
        SELECT o.observation_id, o.obs_month, o.market_id, o.price
        FROM v_price_observations o
        JOIN params p ON p.series_id = o.series_id
        WHERE o.market_id IN (p.market1_id, p.market2_id)
          AND o.obs_date >= make_date(p_year, 1, 1)
          AND o.obs_date <  make_date(p_year + 1, 1, 1)
    ),
    monthly AS (
        SELECT mo.month,
               round(avg(q.price) FILTER (WHERE q.market_id = p.market1_id), 2) AS market1_price,
               round(avg(q.price) FILTER (WHERE q.market_id = p.market2_id), 2) AS market2_price,
               (count(q.observation_id) FILTER (WHERE q.market_id = p.market1_id) > 0) AS market1_available,
               (count(q.observation_id) FILTER (WHERE q.market_id = p.market2_id) > 0) AS market2_available,
               string_agg(q.observation_id::text, ',' ORDER BY q.observation_id)
                   FILTER (WHERE q.market_id = p.market1_id) AS market1_ids,
               string_agg(q.observation_id::text, ',' ORDER BY q.observation_id)
                   FILTER (WHERE q.market_id = p.market2_id) AS market2_ids,
               p.series_id, p.market1_id, p.market2_id, p.market1, p.market2
        FROM months mo
        CROSS JOIN params p
        LEFT JOIN qualified q ON q.obs_month = mo.month
        GROUP BY mo.month, p.series_id, p.market1_id, p.market2_id, p.market1, p.market2
    ),
    classified AS (
        SELECT m.*,
               CASE
                   WHEN m.market1_available AND m.market2_available THEN 'BOTH_MARKETS'
                   WHEN m.market1_available THEN 'HARAR_ONLY'
                   WHEN m.market2_available THEN 'DIREDAWA_ONLY'
                   ELSE 'NEITHER_MARKET'
               END AS classification,
               CASE
                   WHEN NOT m.market1_available AND NOT m.market2_available
                       THEN m.market1 || ', ' || m.market2
                   WHEN NOT m.market1_available THEN m.market1
                   WHEN NOT m.market2_available THEN m.market2
                   ELSE NULL
               END AS missing_market
        FROM monthly m
    )
    SELECT c.month,
           c.market1_price,
           c.market2_price,
           c.market1_available,
           c.market2_available,
           c.classification,
           c.missing_market,
           c.market1_ids,
           c.market2_ids,
           lc.case_id,
           lc.status,
           lc.decision,
           CASE c.classification
               WHEN 'BOTH_MARKETS' THEN
                   format('%s and %s both have a qualifying price (%s vs %s ETB per %s).',
                          c.market1, c.market2, c.market1_price, c.market2_price, p_unit)
               WHEN 'HARAR_ONLY' THEN
                   format('%s has a qualifying price (%s ETB); %s has no qualifying price for this month.',
                          c.market1, c.market1_price, c.market2)
               WHEN 'DIREDAWA_ONLY' THEN
                   format('%s has a qualifying price (%s ETB); %s has no qualifying price for this month.',
                          c.market2, c.market2_price, c.market1)
               ELSE
                   format('Neither %s nor %s has a qualifying price for this month.',
                          c.market1, c.market2)
           END AS explanation
    FROM classified c
    LEFT JOIN LATERAL (
        SELECT rc.case_id, rc.status, rc.decision
        FROM review_cases rc
        JOIN source_observations so ON so.observation_id = rc.observation_id
        WHERE so.series_id = c.series_id
          AND so.market_id IN (c.market1_id, c.market2_id)
          AND so.obs_date >= c.month
          AND so.obs_date <  (c.month + INTERVAL '1 month')::date
        ORDER BY (rc.status = 'OPEN') DESC, rc.opened_at DESC, rc.case_id DESC
        LIMIT 1
    ) lc ON TRUE
    ORDER BY c.month;
END;
$$;

-- ---------------------------------------------------------------------------
-- Traceability: the source observations behind each month of the Group 3
-- report, with the current review case status and decision for every row.
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS report_group3_trace(INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT);
CREATE OR REPLACE FUNCTION report_group3_trace(
    p_year          INTEGER DEFAULT 2025,
    p_commodity_id  INTEGER DEFAULT 52,
    p_unit          TEXT    DEFAULT 'KG',
    p_pricetype     TEXT    DEFAULT 'Retail',
    p_currency      TEXT    DEFAULT 'ETB',
    p_priceflag     TEXT    DEFAULT 'actual',
    p_market1       TEXT    DEFAULT 'Harar',
    p_market2       TEXT    DEFAULT 'Diredawa'
)
RETURNS TABLE (
    month               DATE,
    market_id           INTEGER,
    market              TEXT,
    observation_id      BIGINT,
    obs_date            DATE,
    price               NUMERIC(12,2),
    usdprice            NUMERIC(12,4),
    source_key          TEXT,
    priceflag           TEXT,
    pricetype           TEXT,
    unit                TEXT,
    currency            TEXT,
    record_origin       TEXT,
    case_id             BIGINT,
    case_status         TEXT,
    case_decision       TEXT,
    case_priority       TEXT,
    case_opened_by      TEXT,
    case_resolved_by    TEXT,
    case_resolved_at    TIMESTAMPTZ,
    resolution_reason   TEXT
)
LANGUAGE sql
STABLE
AS $$
    SELECT o.obs_month,
           o.market_id,
           o.market,
           o.observation_id,
           o.obs_date,
           o.price,
           o.usdprice,
           o.source_key,
           o.priceflag,
           o.pricetype,
           o.unit,
           o.currency,
           o.record_origin,
           lc.case_id,
           lc.status,
           lc.decision,
           lc.priority,
           lc.opened_by,
           lc.resolved_by,
           lc.resolved_at,
           lc.resolution_reason
    FROM v_price_observations o
    LEFT JOIN v_latest_case_per_observation lc ON lc.observation_id = o.observation_id
    WHERE o.commodity_id = p_commodity_id
      AND o.unit = p_unit
      AND o.pricetype = p_pricetype
      AND o.currency = p_currency
      AND o.priceflag = p_priceflag
      AND o.market IN (p_market1, p_market2)
      AND o.obs_date >= make_date(p_year, 1, 1)
      AND o.obs_date <  make_date(p_year + 1, 1, 1)
    ORDER BY o.obs_month, o.market;
$$;

COMMENT ON FUNCTION report_group3_monthly(INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) IS
    'Group 3 rule: one row per calendar month with Harar/Diredawa Rice prices, availability, classification, missing market and observation IDs.';
