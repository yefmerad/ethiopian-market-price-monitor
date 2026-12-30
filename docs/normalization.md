# Normalization Analysis

## 1. Relation chosen

The design starts from one flat relation that represents a price row exactly as it
appears in a "one big table" import (the WFP price CSV joined with the market
directory and commodity names):

```
OBSERVATION_FLAT(
  observation_id, obs_date, market_id, market, countryiso3, admin1, admin2,
  latitude, longitude, commodity_id, commodity, category, unit, pricetype,
  currency, priceflag, price, usdprice, import_batch_id
)
```

`observation_id` is the generated surrogate key; the other attributes are the
source values. The relation has 19 attributes.

## 2. Functional dependencies (FDs)

From the data rules of the snapshot:

| ID | Functional dependency | Source of the rule |
| --- | --- | --- |
| F1 | `observation_id → obs_date, market_id, commodity_id, unit, pricetype, currency, priceflag, price, usdprice, import_batch_id` | one row per observation (surrogate key) |
| F2 | `(obs_date, market_id, commodity_id, unit, pricetype, currency, priceflag) → observation_id, price, usdprice, import_batch_id` | the source natural key: one price per date, market and series |
| F3 | `market_id → market, countryiso3, admin1, admin2, latitude, longitude` | market directory: one row per market_id |
| F4 | `commodity_id → commodity, category` | one name and category per commodity_id (96 ids, 96 names) |

In the snapshot the natural key in F2 has no duplicates (verified: 66,125 rows,
66,125 distinct keys), so F2 is a real key constraint and not only a rule.

## 3. Attribute closures

Notation: `X+` is the set of all attributes functionally determined by `X`.

```
{observation_id}+
  = {observation_id}
  ∪ {obs_date, market_id, commodity_id, unit, pricetype, currency, priceflag, price, usdprice, import_batch_id}   (F1)
  ∪ {market, countryiso3, admin1, admin2, latitude, longitude}                                                (F3 via market_id)
  ∪ {commodity, category}                                                                                     (F4 via commodity_id)
  = all 19 attributes                                   -> observation_id is a candidate key.

NK = {obs_date, market_id, commodity_id, unit, pricetype, currency, priceflag}

NK+
  = NK
  ∪ {observation_id, price, usdprice, import_batch_id}   (F2)
  ∪ {market, countryiso3, admin1, admin2, latitude, longitude}   (F3 via market_id ∈ NK)
  ∪ {commodity, category}                                (F4 via commodity_id ∈ NK)
  = all 19 attributes                                   -> NK is a candidate key.

{market_id}+
  = {market_id, market, countryiso3, admin1, admin2, latitude, longitude}   (F3)
  != all 19 attributes                                  -> market_id is NOT a key of OBSERVATION_FLAT.

{commodity_id}+
  = {commodity_id, commodity, category}                 (F4)
  != all 19 attributes                                  -> commodity_id is NOT a key of OBSERVATION_FLAT.

{obs_date, market_id}+
  = {obs_date, market_id, market, countryiso3, admin1, admin2, latitude, longitude}
  (no price, no commodity)                              -> not a key.

{market_id, commodity_id}+
  = {market_id, market, countryiso3, admin1, admin2, latitude, longitude,
     commodity_id, commodity, category}
  (no date, no price)                                   -> not a key.
```

**Candidate keys of OBSERVATION_FLAT:** `{observation_id}` and
`{obs_date, market_id, commodity_id, unit, pricetype, currency, priceflag}` (NK).
NK is minimal: removing any of its seven attributes loses the ability to
determine `price` (the price is recorded per date, market and series).

## 4. Highest normal form of OBSERVATION_FLAT

- **1NF:** yes. All attribute values are atomic.
- **2NF:** no. `market_id` is a proper subset of the candidate key NK, but
  `market_id → market` (F3). That is a partial dependency of a non-prime
  attribute on part of a key. `commodity_id → commodity` (F4) is another one.
  `observation_id` is prime, so F3 through `observation_id` is a transitive
  dependency (`observation_id → market_id → market`), which also violates 3NF.
- **3NF / BCNF:** no, for the same reasons.

Highest normal form of the flat relation: **1NF**.

## 5. Decomposition

The flat relation is decomposed into four relations that match the implemented
tables:

```
MARKETS(market_id, market, countryiso3, admin1, admin2, latitude, longitude)
  FDs: market_id -> market, countryiso3, admin1, admin2, latitude, longitude
  Candidate key: {market_id}
  Every determinant is a candidate key -> BCNF.

COMMODITIES(commodity_id, commodity, category)
  FDs: commodity_id -> commodity, category
       commodity -> commodity_id, category      (in this snapshot the 96 names are unique)
  Candidate keys: {commodity_id}, {commodity}
  Every determinant is a candidate key -> BCNF.

PRICE_SERIES(series_id, commodity_id, unit, pricetype, currency, priceflag)
  FDs: series_id -> commodity_id, unit, pricetype, currency, priceflag
       (commodity_id, unit, pricetype, currency, priceflag) -> series_id
  Candidate keys: {series_id}, {commodity_id, unit, pricetype, currency, priceflag}
  Every determinant is a candidate key -> BCNF.

SOURCE_OBSERVATIONS(observation_id, source_key, obs_date, market_id, series_id,
                    price, usdprice, import_batch_id, record_origin, created_at)
  FDs: observation_id -> all other attributes
       source_key      -> observation_id (and therefore all other attributes)
       (obs_date, market_id, series_id) -> observation_id, source_key, price, usdprice,
                                           import_batch_id, record_origin
       created_at is determined by observation_id (a candidate key)
  Candidate keys: {observation_id}, {source_key}, {obs_date, market_id, series_id}
  No partial or transitive dependency on a non-superkey determinant:
  every non-prime attribute depends on whole candidate keys only -> BCNF.
```

`source_observations` uses a surrogate key `observation_id` and a deterministic
key `source_key`. `series_id` replaces the five series attributes in the
observation table: the two FDs in `PRICE_SERIES` make `series_id` and the
natural series key interchangeable, so no information is lost.

## 6. Is the decomposition lossless?

Yes. Each binary step has a common attribute set that is a candidate key of one
of the two parts, so the join reconstructs the original relation exactly
(lossless-join property):

1. `OBSERVATION_FLAT` = `MARKETS` ⋈ `REST1` on `market_id`.
   `MARKETS ∩ REST1 = {market_id}`, and `market_id → MARKETS` (market_id is the key of MARKETS).
2. `REST1` = `COMMODITIES` ⋈ `REST2` on `commodity_id`.
   `REST2 ∩ COMMODITIES = {commodity_id}`, key of COMMODITIES.
3. `REST2` = `PRICE_SERIES` ⋈ `SOURCE_OBSERVATIONS` on the series key
   (`commodity_id, unit, pricetype, currency, priceflag`, or the equivalent
   surrogate `series_id`), which is a candidate key of `PRICE_SERIES`.

A sequence of lossless binary decompositions is lossless. In the database the
same joins are enforced by foreign keys (`source_observations.market_id`,
`source_observations.series_id`, `price_series.commodity_id`,
`price_series.priceflag`), so the database cannot contain a "spurious" tuple
that joins to nothing.

## 7. Is the decomposition dependency-preserving?

Yes, in the following sense:

- F3 is entirely represented in `MARKETS`; F4 in `COMMODITIES`; the two series
  FDs in `PRICE_SERIES`.
- F1 and F2 are represented in `SOURCE_OBSERVATIONS` as
  `observation_id → obs_date, market_id, series_id, price, usdprice, import_batch_id, record_origin`
  and `(obs_date, market_id, series_id) → observation_id`.
- Every other FD of the flat relation that spanned several groups (for example
  `NK → market`, or `observation_id → commodity`) is still implied: the key
  attributes `market_id` and `series_id` stay in `SOURCE_OBSERVATIONS`, and
  `market_id → market` and `series_id → commodity_id → commodity` are in the
  other relations. So the union of the projected FD sets implies every original
  FD; the join equalities are enforced by the foreign keys.

No update anomaly remains: a market name is stored once (in `MARKETS`), a
commodity name once (in `COMMODITIES`), a series definition once
(in `PRICE_SERIES`), and each observation carries only its key `market_id`,
`series_id` and its measured values `price` and `usdprice`. The only
non-key attribute that is copied is `review_audit.observation_id`; it is a
denormalised copy of `review_cases.observation_id`, kept on purpose so that
audit lookups do not depend on the mutable review table, and it is protected
by its own foreign key.

## 8. Why this matters for the project

- A repeated commodity name in every observation row would make an import
  update dangerous and waste space; the decomposition stores the 153 series
  and 96 commodities once.
- Review operations never touch `source_observations`, so the measurement
  relation stays append-only after import; integrity is enforced by keys,
  CHECK constraints, triggers and role privileges, not by application code
  alone.
