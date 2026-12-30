-- ============================================================================
-- The four general analyst reports.
--
-- Common rules:
--   * A price series is one commodity + unit + pricetype + currency (+ flag).
--   * The price column is used as recorded (no currency or quantity conversion).
--   * A month with no qualifying observation has a NULL price, never zero.
--   * Counts (matched months, coverage counts) include only qualifying observations.
--   * Every report accepts its inputs as parameters. The Python application passes
--     them with bound parameters (%s); no user text is concatenated into SQL.
-- ============================================================================

-- ---------------------------------------------------------------------------
-- REPORT 1 - PRICE HISTORY
-- Every calendar month in the selected range for one market and one series.
-- Months are generated with a recursive CTE; months without an observation
-- show price = NULL and observation_count = 0. The current review case status
-- and decision are shown where a case exists for an observation in the month.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_price_history(
    p_market_id    INTEGER,
    p_commodity_id INTEGER,
    p_unit         TEXT,
    p_pricetype    TEXT,
    p_currency     TEXT,
    p_priceflag    TEXT,
    p_from         DATE,
    p_to           DATE
)
RETURNS TABLE (
    month             DATE,
    market            TEXT,
    commodity         TEXT,
    unit              TEXT,
    pricetype         TEXT,
    currency          TEXT,
    priceflag         TEXT,
    price             NUMERIC(12,2),
    observation_count INTEGER,
    observation_ids   TEXT,
    case_id           BIGINT,
    case_status       TEXT,
    case_decision     TEXT
)
LANGUAGE plpgsql
STABLE
AS $$
#variable_conflict use_column
BEGIN
    IF p_from IS NULL OR p_to IS NULL OR date_trunc('month', p_from) > date_trunc('month', p_to) THEN
        RAISE EXCEPTION 'Invalid reporting range: the start month must not be after the end month'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH RECURSIVE months AS (
        SELECT date_trunc('month', p_from)::date AS month
        UNION ALL
        SELECT (month + INTERVAL '1 month')::date
        FROM months
        WHERE (month + INTERVAL '1 month')::date <= date_trunc('month', p_to)::date
    ),
    series AS (
        SELECT ps.series_id, ps.unit, ps.pricetype, ps.currency::TEXT AS currency, ps.priceflag, c.commodity
        FROM price_series ps
        JOIN commodities c ON c.commodity_id = ps.commodity_id
        WHERE ps.commodity_id = p_commodity_id
          AND ps.unit = p_unit
          AND ps.pricetype = p_pricetype
          AND ps.currency = p_currency
          AND ps.priceflag = p_priceflag
    ),
    monthly AS (
        SELECT o.obs_month AS month,
               avg(o.price) AS price,
               count(*) AS observation_count,
               string_agg(o.observation_id::text, ',' ORDER BY o.observation_id) AS observation_ids
        FROM v_price_observations o
        JOIN series s ON s.series_id = o.series_id
        WHERE o.market_id = p_market_id
          AND o.obs_date >= date_trunc('month', p_from)::date
          AND o.obs_date <  (date_trunc('month', p_to) + INTERVAL '1 month')::date
        GROUP BY o.obs_month
    )
    SELECT mo.month,
           mk.market,
           s.commodity,
           s.unit,
           s.pricetype,
           s.currency,
           s.priceflag,
           round(ag.price, 2)                          AS price,
           COALESCE(ag.observation_count, 0)::INTEGER  AS observation_count,
           ag.observation_ids,
           lc.case_id,
           lc.status                                   AS case_status,
           lc.decision                                 AS case_decision
    FROM months mo
    LEFT JOIN series s   ON TRUE
    LEFT JOIN markets mk ON mk.market_id = p_market_id
    LEFT JOIN monthly ag ON ag.month = mo.month
    LEFT JOIN LATERAL (
        SELECT rc.case_id, rc.status, rc.decision
        FROM review_cases rc
        JOIN source_observations so ON so.observation_id = rc.observation_id
        WHERE so.market_id = p_market_id
          AND so.series_id = s.series_id
          AND so.obs_date >= mo.month
          AND so.obs_date <  (mo.month + INTERVAL '1 month')::date
        ORDER BY (rc.status = 'OPEN') DESC, rc.opened_at DESC, rc.case_id DESC
        LIMIT 1
    ) lc ON TRUE
    ORDER BY mo.month;
END;
$$;

-- ---------------------------------------------------------------------------
-- REPORT 2 - MARKET COMPARISON (matched months)
-- For every month with a qualifying price at BOTH markets, show both prices
-- and (price at market 1) - (price at market 2).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_market_comparison(
    p_market1_id   INTEGER,
    p_market2_id   INTEGER,
    p_commodity_id INTEGER,
    p_unit         TEXT,
    p_pricetype    TEXT,
    p_currency     TEXT,
    p_priceflag    TEXT,
    p_from         DATE,
    p_to           DATE
)
RETURNS TABLE (
    month                    DATE,
    market1                  TEXT,
    market2                  TEXT,
    price_market1            NUMERIC(12,2),
    price_market2            NUMERIC(12,2),
    price_difference         NUMERIC(12,2),
    market1_observation_ids  TEXT,
    market2_observation_ids  TEXT,
    market1_case_status      TEXT,
    market1_case_decision    TEXT,
    market2_case_status      TEXT,
    market2_case_decision    TEXT
)
LANGUAGE plpgsql
STABLE
AS $$
#variable_conflict use_column
BEGIN
    IF p_from IS NULL OR p_to IS NULL OR date_trunc('month', p_from) > date_trunc('month', p_to) THEN
        RAISE EXCEPTION 'Invalid reporting range: the start month must not be after the end month'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH RECURSIVE months AS (
        SELECT date_trunc('month', p_from)::date AS month
        UNION ALL
        SELECT (month + INTERVAL '1 month')::date
        FROM months
        WHERE (month + INTERVAL '1 month')::date <= date_trunc('month', p_to)::date
    ),
    obs AS (
        SELECT o.obs_month, o.market_id, o.price, o.observation_id, o.series_id
        FROM v_price_observations o
        WHERE o.market_id IN (p_market1_id, p_market2_id)
          AND o.commodity_id = p_commodity_id
          AND o.unit = p_unit
          AND o.pricetype = p_pricetype
          AND o.currency = p_currency
          AND o.priceflag = p_priceflag
          AND o.obs_date >= date_trunc('month', p_from)::date
          AND o.obs_date <  (date_trunc('month', p_to) + INTERVAL '1 month')::date
    ),
    by_market AS (
        SELECT obs.obs_month AS month,
               obs.market_id,
               avg(obs.price) AS price,
               string_agg(obs.observation_id::text, ',' ORDER BY obs.observation_id) AS ids
        FROM obs
        GROUP BY obs.obs_month, obs.market_id
    ),
    matched AS (
        SELECT mo.month,
               m1.price AS price1, m1.ids AS ids1,
               m2.price AS price2, m2.ids AS ids2
        FROM months mo
        JOIN by_market m1 ON m1.month = mo.month AND m1.market_id = p_market1_id
        JOIN by_market m2 ON m2.month = mo.month AND m2.market_id = p_market2_id
    )
    SELECT ma.month,
           mk1.market,
           mk2.market,
           round(ma.price1, 2),
           round(ma.price2, 2),
           round(ma.price1 - ma.price2, 2) AS price_difference,
           ma.ids1,
           ma.ids2,
           lc1.status, lc1.decision,
           lc2.status, lc2.decision
    FROM matched ma
    JOIN markets mk1 ON mk1.market_id = p_market1_id
    JOIN markets mk2 ON mk2.market_id = p_market2_id
    LEFT JOIN LATERAL (
        SELECT rc.case_id, rc.status, rc.decision
        FROM review_cases rc
        JOIN source_observations so ON so.observation_id = rc.observation_id
        WHERE so.market_id = p_market1_id
          AND so.obs_date >= ma.month
          AND so.obs_date <  (ma.month + INTERVAL '1 month')::date
          AND so.series_id IN (
              SELECT ps.series_id FROM price_series ps
              WHERE ps.commodity_id = p_commodity_id AND ps.unit = p_unit
                AND ps.pricetype = p_pricetype AND ps.currency = p_currency AND ps.priceflag = p_priceflag)
        ORDER BY (rc.status = 'OPEN') DESC, rc.opened_at DESC, rc.case_id DESC
        LIMIT 1
    ) lc1 ON TRUE
    LEFT JOIN LATERAL (
        SELECT rc.case_id, rc.status, rc.decision
        FROM review_cases rc
        JOIN source_observations so ON so.observation_id = rc.observation_id
        WHERE so.market_id = p_market2_id
          AND so.obs_date >= ma.month
          AND so.obs_date <  (ma.month + INTERVAL '1 month')::date
          AND so.series_id IN (
              SELECT ps.series_id FROM price_series ps
              WHERE ps.commodity_id = p_commodity_id AND ps.unit = p_unit
                AND ps.pricetype = p_pricetype AND ps.currency = p_currency AND ps.priceflag = p_priceflag)
        ORDER BY (rc.status = 'OPEN') DESC, rc.opened_at DESC, rc.case_id DESC
        LIMIT 1
    ) lc2 ON TRUE
    ORDER BY ma.month;
END;
$$;

-- ---------------------------------------------------------------------------
-- REPORT 2 (continued) - excluded months, derived with a set operation (EXCEPT).
-- Every calendar month in the range EXCEPT the months matched by both markets.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_market_comparison_excluded(
    p_market1_id   INTEGER,
    p_market2_id   INTEGER,
    p_commodity_id INTEGER,
    p_unit         TEXT,
    p_pricetype    TEXT,
    p_currency     TEXT,
    p_priceflag    TEXT,
    p_from         DATE,
    p_to           DATE
)
RETURNS TABLE (
    month           DATE,
    market1_missing BOOLEAN,
    market2_missing BOOLEAN,
    reason          TEXT
)
LANGUAGE plpgsql
STABLE
AS $$
#variable_conflict use_column
BEGIN
    IF p_from IS NULL OR p_to IS NULL OR date_trunc('month', p_from) > date_trunc('month', p_to) THEN
        RAISE EXCEPTION 'Invalid reporting range: the start month must not be after the end month'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH RECURSIVE months AS (
        SELECT date_trunc('month', p_from)::date AS month
        UNION ALL
        SELECT (month + INTERVAL '1 month')::date
        FROM months
        WHERE (month + INTERVAL '1 month')::date <= date_trunc('month', p_to)::date
    ),
    by_market AS (
        SELECT o.market_id, o.obs_month AS month, avg(o.price) AS price
        FROM v_price_observations o
        WHERE o.market_id IN (p_market1_id, p_market2_id)
          AND o.commodity_id = p_commodity_id
          AND o.unit = p_unit
          AND o.pricetype = p_pricetype
          AND o.currency = p_currency
          AND o.priceflag = p_priceflag
          AND o.obs_date >= date_trunc('month', p_from)::date
          AND o.obs_date <  (date_trunc('month', p_to) + INTERVAL '1 month')::date
        GROUP BY o.market_id, o.obs_month
    ),
    matched_months AS (
        SELECT mo.month
        FROM months mo
        JOIN by_market m1 ON m1.month = mo.month AND m1.market_id = p_market1_id
        JOIN by_market m2 ON m2.month = mo.month AND m2.market_id = p_market2_id
    ),
    excluded_months AS (
        SELECT mo.month FROM months mo
        EXCEPT
        SELECT mm.month FROM matched_months mm
    )
    SELECT ex.month,
           (m1.month IS NULL) AS market1_missing,
           (m2.month IS NULL) AS market2_missing,
           CASE
               WHEN m1.month IS NULL AND m2.month IS NULL THEN 'No qualifying price at either market'
               WHEN m1.month IS NULL THEN format('No qualifying price at %s', (SELECT market FROM markets WHERE market_id = p_market1_id))
               ELSE format('No qualifying price at %s', (SELECT market FROM markets WHERE market_id = p_market2_id))
           END AS reason
    FROM excluded_months ex
    LEFT JOIN by_market m1 ON m1.month = ex.month AND m1.market_id = p_market1_id
    LEFT JOIN by_market m2 ON m2.month = ex.month AND m2.market_id = p_market2_id
    ORDER BY ex.month;
END;
$$;

-- ---------------------------------------------------------------------------
-- REPORT 3 - CHANGES TO REVIEW
-- Large price changes between CONSECUTIVE calendar months at one market,
-- detected with the LAG window function. Months separated by a missing month
-- are never compared: the previous row must be exactly the month before.
--
-- THRESHOLD: a large change is a month-over-month percentage change whose
-- absolute value is at least p_threshold_pct (default 10.00 %).
-- Only the source price flags in p_priceflags are included; each flag is
-- evaluated separately and its value is shown in the result.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_price_changes(
    p_market_id    INTEGER,
    p_commodity_id INTEGER,
    p_unit         TEXT,
    p_pricetype    TEXT,
    p_currency     TEXT,
    p_priceflags   TEXT[],
    p_from         DATE,
    p_to           DATE,
    p_threshold_pct NUMERIC DEFAULT 10.00
)
RETURNS TABLE (
    market           TEXT,
    commodity        TEXT,
    unit             TEXT,
    pricetype        TEXT,
    currency         TEXT,
    priceflag        TEXT,
    previous_month   DATE,
    current_month    DATE,
    previous_price   NUMERIC(12,2),
    current_price    NUMERIC(12,2),
    price_change     NUMERIC(12,2),
    pct_change       NUMERIC(10,2),
    direction        TEXT,
    previous_observation_ids TEXT,
    current_observation_ids  TEXT,
    threshold_pct    NUMERIC(10,2)
)
LANGUAGE plpgsql
STABLE
AS $$
#variable_conflict use_column
BEGIN
    IF p_from IS NULL OR p_to IS NULL OR date_trunc('month', p_from) > date_trunc('month', p_to) THEN
        RAISE EXCEPTION 'Invalid reporting range: the start month must not be after the end month'
            USING ERRCODE = '22023';
    END IF;
    IF p_threshold_pct IS NULL OR p_threshold_pct < 0 THEN
        RAISE EXCEPTION 'The threshold percentage must be zero or greater'
            USING ERRCODE = '22023';
    END IF;
    IF p_priceflags IS NULL OR cardinality(p_priceflags) = 0 THEN
        RAISE EXCEPTION 'At least one price flag must be selected'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH monthly AS (
        SELECT o.obs_month AS month,
               o.priceflag,
               avg(o.price) AS price,
               string_agg(o.observation_id::text, ',' ORDER BY o.observation_id) AS ids
        FROM v_price_observations o
        WHERE o.market_id = p_market_id
          AND o.commodity_id = p_commodity_id
          AND o.unit = p_unit
          AND o.pricetype = p_pricetype
          AND o.currency = p_currency
          AND o.priceflag = ANY (p_priceflags)
          AND o.obs_date >= date_trunc('month', p_from)::date
          AND o.obs_date <  (date_trunc('month', p_to) + INTERVAL '1 month')::date
        GROUP BY o.obs_month, o.priceflag
    ),
    with_lag AS (
        SELECT m.*,
               lag(m.month) OVER w AS prev_month,
               lag(m.price) OVER w AS prev_price,
               lag(m.ids)   OVER w AS prev_ids
        FROM monthly m
        WINDOW w AS (PARTITION BY m.priceflag ORDER BY m.month)
    )
    SELECT mk.market,
           c.commodity,
           s.unit,
           s.pricetype,
           s.currency,
           wl.priceflag,
           wl.prev_month,
           wl.month                                                        AS current_month,
           round(wl.prev_price, 2)                                         AS previous_price,
           round(wl.price, 2)                                              AS current_price,
           round(wl.price - wl.prev_price, 2)                              AS price_change,
           round((wl.price - wl.prev_price) / wl.prev_price * 100, 2)      AS pct_change,
           CASE WHEN wl.price > wl.prev_price THEN 'increase' ELSE 'decrease' END AS direction,
           wl.prev_ids,
           wl.ids,
           round(p_threshold_pct, 2)
    FROM with_lag wl
    JOIN markets mk ON mk.market_id = p_market_id
    CROSS JOIN LATERAL (
        SELECT c2.commodity FROM commodities c2 WHERE c2.commodity_id = p_commodity_id
    ) c
    CROSS JOIN LATERAL (
        SELECT ps.unit, ps.pricetype, ps.currency::TEXT AS currency
        FROM price_series ps
        WHERE ps.commodity_id = p_commodity_id AND ps.unit = p_unit
          AND ps.pricetype = p_pricetype AND ps.currency = p_currency
          AND ps.priceflag = wl.priceflag
        LIMIT 1
    ) s
    -- Consecutive calendar months only: a gap (missing month) breaks the comparison.
    WHERE wl.prev_month = (wl.month - INTERVAL '1 month')::date
      AND abs((wl.price - wl.prev_price) / wl.prev_price * 100) >= p_threshold_pct
    ORDER BY wl.month, wl.priceflag;
END;
$$;

-- ---------------------------------------------------------------------------
-- REPORT 4 - COVERAGE
-- For every market in the selected administrative area (including markets with
-- zero qualifying months), count the distinct months with a qualifying price.
-- When several price flags are selected, one row is produced for each flag.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION report_coverage(
    p_admin1       TEXT,
    p_commodity_id INTEGER,
    p_unit         TEXT,
    p_pricetype    TEXT,
    p_currency     TEXT,
    p_priceflags   TEXT[],
    p_from         DATE,
    p_to           DATE
)
RETURNS TABLE (
    admin1                   TEXT,
    market_id                INTEGER,
    market                   TEXT,
    priceflag                TEXT,
    qualifying_months        INTEGER,
    qualifying_observations  BIGINT,
    first_month              DATE,
    last_month               DATE
)
LANGUAGE plpgsql
STABLE
AS $$
#variable_conflict use_column
BEGIN
    IF p_from IS NULL OR p_to IS NULL OR date_trunc('month', p_from) > date_trunc('month', p_to) THEN
        RAISE EXCEPTION 'Invalid reporting range: the start month must not be after the end month'
            USING ERRCODE = '22023';
    END IF;
    IF p_priceflags IS NULL OR cardinality(p_priceflags) = 0 THEN
        RAISE EXCEPTION 'At least one price flag must be selected'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH flags AS (
        SELECT DISTINCT unnest(p_priceflags) AS priceflag
    ),
    area_markets AS (
        SELECT m.market_id, m.market, m.admin1
        FROM markets m
        WHERE m.admin1 = p_admin1
    ),
    observed AS (
        SELECT o.market_id,
               o.priceflag,
               count(DISTINCT o.obs_month) AS qualifying_months,
               count(*)                     AS qualifying_observations,
               min(o.obs_month)             AS first_month,
               max(o.obs_month)             AS last_month
        FROM v_price_observations o
        WHERE o.commodity_id = p_commodity_id
          AND o.unit = p_unit
          AND o.pricetype = p_pricetype
          AND o.currency = p_currency
          AND o.priceflag = ANY (p_priceflags)
          AND o.admin1 = p_admin1
          AND o.obs_date >= date_trunc('month', p_from)::date
          AND o.obs_date <  (date_trunc('month', p_to) + INTERVAL '1 month')::date
        GROUP BY o.market_id, o.priceflag
    )
    SELECT am.admin1,
           am.market_id,
           am.market,
           f.priceflag,
           COALESCE(ob.qualifying_months, 0)::INTEGER,
           COALESCE(ob.qualifying_observations, 0)::BIGINT,
           ob.first_month,
           ob.last_month
    FROM area_markets am
    CROSS JOIN flags f
    LEFT JOIN observed ob ON ob.market_id = am.market_id AND ob.priceflag = f.priceflag
    ORDER BY am.market, f.priceflag;
END;
$$;
