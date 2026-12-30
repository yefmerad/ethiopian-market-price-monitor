# Later-Lecture Technology Assessment: Star Schema for Monthly Price Analysis

## Problem it could solve

The analyst reports keep asking the same question in different shapes: price
level, price change and coverage per month, market, commodity and series. In
the current design these are answered from the normalized tables
(`source_observations`, `markets`, `price_series`, `commodities`, `price_flags`)
with joins, plus one materialized view (`mv_monthly_price_summary`) that stores
one monthly row per market and series. The materialized view is effectively a
single flat fact table with descriptive columns embedded. A star schema would
make the same data a proper dimensional model:

```
                 dim_date (month_key, year, quarter, month_number, month_name)
                    |
dim_market (market_key, market_id, market, admin1, admin2, latitude, longitude)
                    |
fact_monthly_price (date_key, market_key, commodity_key, series_key, priceflag_key,
                    observation_count, avg_price, min_price, max_price)
                    |
        +-----------+---------------------------+
        |                                       |
dim_commodity (commodity_key, commodity_id,   dim_series (series_key, unit, pricetype,
               commodity, category)                        currency, priceflag)
```

The fact grain would be one row per month × market × series × price flag (the
same grain as the materialized view). Analysis queries would join the fact only
to the dimension they filter on, and "slice by year", "slice by admin1" or
"slice by price flag" become simple dimension filters.

## Why it may be useful for this project

- Reports 1–4 and the Group 3 rule all aggregate the same measures by month,
  market, commodity, series and price flag. A star schema makes these
  dimensions explicit and lets the analyst add new slices (for example by
  `admin2` or by quarter) without changing the fact table.
- Ethiopian market coverage analysis is naturally dimensional: "how many
  markets in each admin1 have data in each quarter?" becomes a join of
  `fact_monthly_price` with `dim_market` and `dim_date`.
- The Group 3 "months missing at one market" question can be answered by
  joining the fact to `dim_date` and `dim_market` and looking for missing
  date/market combinations, which is the classic coverage use of a date
  dimension.

## Advantages

- Simpler, faster analytical queries: fewer joins than a normalized chain
  (observation → series → commodity), and the monthly aggregation is computed
  once at load time.
- Clear separation of measuring (facts) from describing (dimensions); a
  surrogate key in each dimension keeps history if names change.
- The design is easy to explain to non-technical analysts (a "month × market ×
  series" cube) and is supported by all BI tools.
- It fits the existing PostgreSQL knowledge: it can be implemented as tables
  loaded by the import, or as materialized views over the normalized schema.

## Disadvantages

- **Redundancy and storage**: monthly summaries duplicate what the normalized
  observations already imply; they must be refreshed (the current materialized
  view already shows this trade-off).
- **ETL complexity**: every import must update the dimensions and recompute the
  fact, and late-arriving or corrected observations must be handled carefully
  so that the fact does not become stale.
- **Loss of detail**: the monthly grain cannot answer questions that need a
  single observation (for example "which observation ID supports this month?",
  which the Group 3 rule requires). The trace would still need the normalized
  `source_observations` table.
- **Frozen dimensions**: changing a market's `admin1` in the source directory
  would require a careful dimension update; the current normalized model
  updates one row.
- **Over-engineering for the assignment**: with 66,125 observations and a few
  hundred series rows, the normalized schema plus indexes answers every report
  in milliseconds (the EXPLAIN ANALYZE comparison shows 0.21 ms for the price
  history query after one composite index).

## Is implementation necessary?

No. The assignment requires an optional technique assessment, not its
implementation. The project already has:

- a monthly pre-aggregated summary in the materialized view
  (`mv_monthly_price_summary`) with the same dimensions and measures that the
  fact table would hold;
- JSON import metadata (`import_batches.metadata` JSONB) for provenance.

If the project grew to several commodities and years with many analysts, the
recommended next step would be to promote `mv_monthly_price_summary` into a
true star schema (`fact_monthly_price` + `dim_date`, `dim_market`,
`dim_commodity`, `dim_series`, `dim_priceflag`) refreshed by the same import
transaction, while keeping `source_observations` as the traceable base for
audits and Group 3 observation IDs.

## Alternatives considered

| Technique | Fit for this project | Verdict |
| --- | --- | --- |
| JSON for import metadata | Low effort, high value for provenance | **Already implemented** (`import_batches.metadata` JSONB, rejections as JSONB). |
| Star schema for monthly analysis | Good conceptual fit with the existing materialized view | **Assessed here**; optional extension. |
| Knowledge graph for markets and administrative areas | Interesting for admin hierarchies, but the directory has only two admin levels and no graph queries are required | Not needed. |
| Vector search over dataset documentation | No unstructured text corpus in the project | Not suitable. |
