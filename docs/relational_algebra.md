# Relational Algebra for the Group 3 Report

This document gives the relational algebra (RA) expressions behind
**Group 3 - Monthly Rice Price Availability: Harar vs Diredawa (2025)** and
shows how each step maps to the SQL in `sql/group3_rule.sql`.

## Notation

- `σ_cond(R)` selection, `π_A(R)` projection, `R ⋈_cond S` join,
  `R ⟕_cond S` left outer join, `R × S` Cartesian product, `R − S` set difference.
- `γ_{group; agg}` grouping/aggregation extension: groups by the listed
  attributes and computes the aggregates; `avg(price)`, `count()`,
  `agg_ids(X)` = concatenation of observation ids in the group.
- `M` is the calendar relation of the 12 reporting months
  `{2025-01-01, …, 2025-12-01}`. Relational algebra has no recursion; the SQL
  generates `M` with a recursive CTE (`WITH RECURSIVE months`).
- `NULL` denotes a missing price. It is the value of an absent observation, not
  a numeric zero, and no arithmetic is done with it.

## Step 1 - Selection of the assigned series and year

The WFP `priceflag` must be exactly `actual`; other flags (`aggregate`,
`actual,aggregate`) are excluded. `Rice` is commodity_id 52; `Rice (imported)`
(commodity_id 64) is a different series and is never chosen. The unit is the
source value `KG` (the assignment calls it 1 KG).

```
SERIES_PS  = π_{series_id}( σ_{commodity_id = 52 ∧ unit = 'KG' ∧ pricetype = 'Retail'
                              ∧ currency = 'ETB' ∧ priceflag = 'actual'} (PRICE_SERIES) )

QUALIFIED  = σ_{obs_date ≥ 2025-01-01 ∧ obs_date < 2026-01-01}
             ( SOURCE_OBSERVATIONS ⋈_{series_id} SERIES_PS )
```

Corresponding SQL (CTEs `params` and `qualified` in `report_group3_monthly`):

```sql
FROM v_price_observations o JOIN params p ON p.series_id = o.series_id
WHERE o.market_id IN (p.market1_id, p.market2_id)
  AND o.obs_date >= DATE '2025-01-01' AND o.obs_date < DATE '2026-01-01'
```

`params` also holds the two market ids resolved by name: Harar = 3075 and
Diredawa = 472 (`JOIN markets m1 ON m1.market = 'Harar'`, `m2 … 'Diredawa'`).

## Step 2 - Selection per market and monthly aggregation

```
HARAR    = σ_{market_id = 3075}(QUALIFIED)
DIREDAWA = σ_{market_id = 472}(QUALIFIED)

HM = ρ_{month, harar_price, harar_count, harar_ids}(
        γ_{month = month(obs_date);
          avg(price) AS harar_price, count() AS harar_count, agg_ids(observation_id) AS harar_ids}
        (HARAR) )

DM = ρ_{month, diredawa_price, diredawa_count, diredawa_ids}(
        γ_{month = month(obs_date);
          avg(price) AS diredawa_price, count() AS diredawa_count, agg_ids(observation_id) AS diredawa_ids}
        (DIREDAWA) )
```

`month(obs_date)` is `date_trunc('month', obs_date)::date`. If a market has no
observation in a month, the group simply does not exist: `HM` (or `DM`) has no
row for that month. In SQL this is the `monthly` CTE with
`avg(q.price) FILTER (WHERE q.market_id = p.market1_id)` and
`string_agg(q.observation_id::text, ',' ORDER BY q.observation_id) FILTER (…)`.

## Step 3 - Outer join with the calendar, availability and classification

```
PAIRS = ( M ⟕_{month} HM ) ⟕_{month} DM
```

Equivalently, in basic RA without outer join:

```
PAIRS = ( M ⋈_{month} HM ) ⋈_{month} DM
      ∪ π_{M.month}( M ⋈_{month} HM ) × {(NULL diredawa_price, 0 count, NULL ids)}
      ∪ π_{M.month}( M ⋈_{month} DM ) × {(NULL harar_price, 0 count, NULL ids)}
      ∪ ( M − π_{month}(HM ∪ DM) ) × {(NULL, NULL, 0, 0, NULL, NULL)}
```

The `⟕` keeps all 12 rows of `M`. Availability is derived, never guessed:

```
harar_available    = (harar_count   > 0)
diredawa_available = (diredawa_count > 0)
```

Classification and missing market (extended projection):

```
BOTH_MARKETS  : harar_available ∧  diredawa_available          missing_market = NULL
HARAR_ONLY    : harar_available ∧ ¬diredawa_available          missing_market = 'Diredawa'
DIREDAWA_ONLY : ¬harar_available ∧  diredawa_available         missing_market = 'Harar'
NEITHER_MARKET: ¬harar_available ∧ ¬diredawa_available         missing_market = 'Harar, Diredawa'
```

Corresponding SQL (CTEs `months`, `monthly`, `classified`): the `CROSS JOIN
params` gives the `M × {series, market1, market2}` grid, the `LEFT JOIN
qualified q ON q.obs_month = mo.month` is the outer join, and the two `CASE`
expressions compute `classification` and `missing_market`. The explanation text
is a `CASE` on the classification.

## Step 4 - Projection of the report row

```
REPORT = π_{month, harar_price, diredawa_price, harar_available, diredawa_available,
            classification, missing_market, harar_ids, diredawa_ids, explanation}
         ( M ⟕_{month} HM ⟕_{month} DM ⋈ REVIEW_STATUS )
```

`REVIEW_STATUS` attaches the latest review case of any observation behind the
month (the `LEFT JOIN LATERAL (SELECT … FROM review_cases … LIMIT 1)` in the
final `SELECT`). `ORDER BY month` presents the 12 months in calendar order.

## Result of the relational expression (actual 2025 data)

`REPORT` has 12 rows, one per month. `BOTH_MARKETS` = 11, `DIREDAWA_ONLY` = 1
(July 2025, missing_market = `Harar`), `HARAR_ONLY` = 0, `NEITHER_MARKET` = 0.
The full table with observation IDs is in `evidence/group3_report.txt`.

## Appendix - Report 2 (Market comparison) in RA

```
H = γ_{month; avg(price) AS p}( σ_{market_id = first}(QUALIFIED) )
D = γ_{month; avg(price) AS p}( σ_{market_id = second}(QUALIFIED) )
MATCHED  = π_{month, H.p AS price_first, D.p AS price_second, H.p − D.p AS difference}( H ⋈_{month} D )
EXCLUDED = M − π_{month}(MATCHED)                  -- the EXCEPT set operation
```

`report_market_comparison` returns `MATCHED` (11 months in 2025);
`report_market_comparison_excluded` computes `EXCLUDED` with SQL `EXCEPT` and
returns July 2025 with the reason `No qualifying price at Harar`. Matched
months = 11, excluded months = 1, 11 + 1 = 12 calendar months. No missing price
is replaced by zero anywhere in these expressions.
