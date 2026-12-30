# Data Ethics

## 1. Coverage limitation of the WFP market data

The market directory lists **327 markets**, but the price file refers to only
**129** of them. Many markets in the directory have no price observation at
all, and even a well-covered market can miss a month: Harar, one of the two
assigned markets, has **no qualifying Rice (KG, Retail, ETB, actual)
observation in July 2025**, while Diredawa has one (150 ETB). The dataset is a
sample of monitored markets, not a census: **it does not represent every
Ethiopian market**, and it does not represent all markets in a region equally.
For the assigned series, the coverage report shows that 62 of the 70 markets in
Oromia have zero qualifying months in 2025 (`evidence/reports_results.txt`).

## 2. Effect of incomplete coverage on price comparisons

- A month with no observation is **missing**, not cheap. July 2025 is reported
  as `DIREDAWA_ONLY` (missing market: Harar), not as "Harar price 0" or
  "Harar is cheaper".
- Market comparison (Report 2) excludes July and reports it with `EXCEPT`, so
  the difference is not calculated from a one-sided month. The matched-month
  count (11 of 12) tells the reader how complete the comparison is.
- Changes to review (Report 3) never compare across a missing month: the
  June → August change at Harar (150 → 130) is not shown although the
  percentage is above the threshold, because July is missing. Otherwise the
  report would claim a "monthly change" that spans two months.
- Averages and coverage counts use only months with a qualifying observation,
  and reports print the flags and filters used (actual only, not aggregate).

## 3. Who may be affected by an incorrect food-price comparison

- **Households and vulnerable groups**: agencies may use price reports to plan
  food assistance, cash transfers or market interventions. Treating a missing
  market as zero, or comparing unequal series (Rice vs Rice (imported),
  KG vs 100 KG), could understate prices in a place and misdirect aid.
- **Analysts and decision makers** in a food security agency, who may publish a
  comparison that looks complete but rests on one market.
- **WFP and data partners**, whose reputation and data trust are affected if
  derived reports misstate their observations.
- **Traders and local authorities**, who may be judged on price movements that
  were measured incorrectly.

## 4. Why missing prices must not be interpreted as zero

A zero price would mean "this market recorded a free product". A missing price
means "no qualifying observation was recorded or it was filtered out". Zero
also silently changes averages, differences and percentage changes: one zero
would pull a market average down and make a "price drop" appear. That is why
this project stores missing prices as SQL `NULL`, never uses `COALESCE` to
replace them with zero, generates missing months and shows them as `NULL`, and
excludes months without a pair from comparisons. The tests
(`tests/test_missing_data.py`) check `harar_price IS NULL` and `!= 0`.

## 5. Why source provenance matters

- Each observation keeps its source IDs and values: `market_id` (for example
  Harar 3075, Diredawa 472), `commodity_id` (Rice 52, not 64), the source unit
  (`KG`, not `100 KG`), price type, currency, price flag, the recorded `price`
  and `usdprice`. No price is converted or corrected.
- Every row can be traced to the import batch and to the SHA-256 of the source
  file; rejections keep the original record and reason.
- The project uses the supplied course snapshot only (WFP via HDX, retrieved
  2026-11-28) and does not replace it with newer online data. The WFP license
  (CC BY 3.0 IGO) requires attribution; the catalog and license links are in
  the README, `data/README.md`, the report and this repository.
- `wfp_food_prices_eth.csv` matches the published checksum; the market CSV was
  rebuilt from the attached document. This difference is stated openly in
  `data/README.md` and `evidence/data_checksums.txt` instead of being hidden.

## 6. Why analyst and reviewer permissions are important

- **Least privilege**: an analyst can read reports, observations and case
  status but cannot change data or decisions; a reviewer can file and resolve
  cases but cannot change the original prices or audit records; the importer
  can load data but has no review access. This prevents a wrong report or a
  mistaken edit from rewriting the evidence behind a published price.
- **Separation of duties**: the person who prepares a report is not the person
  who silently changes the underlying values.
- **Audit trail**: every resolution is written to `review_audit` by a database
  trigger, together with the reviewer and time, and resolved cases, history
  and audit rows cannot be changed or deleted (enforced by triggers and
  privileges). A resolution made with plain SQL outside the application is
  audited too (`tests/test_reviews.py`).
- Review actions never modify `source_observations`: the original WFP prices
  stay available for verification even if a case concludes that a value needs
  follow-up.

## 7. Why test observations must be distinguishable from real WFP observations

Synthetic fixtures (missing months, equal prices, both markets missing) are
needed to prove the Group 3 rule handles every case, but they must never be
mistaken for real price records. The project enforces this at the database
level:

- test rows use `record_origin = 'test'` and a `source_key` starting with
  `TEST:`; real rows use `record_origin = 'wfp'` and `wfp:<sha256>`;
- a CHECK constraint ties the origin flag to the key prefix, so a test row
  cannot be inserted as `wfp` and a WFP row cannot use the `TEST:` prefix;
- the synthetic fixtures live only in `sql/seed_test_data.sql` for the
  disposable test database (year 2030); the real database and the real 2025
  report contain no synthetic rows (tested in `tests/test_group3.py` and
  `tests/test_missing_data.py`).

## 8. Communication of uncertainty

Reports state the filters and the role that produced them, show missing months
and missing markets explicitly, report matched and excluded counts, and show
observation IDs so that every figure can be checked against the source. The
Group 3 report distinguishes four states instead of implying a price when there
is none.
