# Data files

These files are the supplied **course snapshot** of the WFP Ethiopia food price data.
They are not downloaded again, and no newer online version is used.

| File | Rows | Description |
| --- | --- | --- |
| `wfp_food_prices_eth.csv` | 66,125 data rows | WFP price observations, January 2000 to September 2026, 16 columns. |
| `wfp_markets_eth.csv` | 327 data rows | WFP market directory, 7 columns (market_id, market, countryiso3, admin1, admin2, latitude, longitude). |
| `Data_Source.txt` | - | Attribution, license, download links and SHA-256 checksums of the original downloads. |

## Provenance and license

- Publisher: World Food Programme (WFP), WFP Price Database, distributed through the Humanitarian Data Exchange (HDX).
- Dataset catalog: <https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia>
- License: Creative Commons Attribution 3.0 IGO (CC BY 3.0 IGO) - <https://creativecommons.org/licenses/by/3.0/igo/legalcode>
- Snapshot date given in `Data_Source.txt`: the public CSVs were retrieved on 2026-11-28.

## Checksums (see `evidence/data_checksums.txt`)

| File | SHA-256 | Notes |
| --- | --- | --- |
| `wfp_food_prices_eth.csv` | `22df31f0f8feeb960baff7aa8addb97c349fe20568f997e12ae660780ae4fc5f` | Matches `Data_Source.txt` exactly. This file came unmodified from the supplied ZIP. |
| `wfp_markets_eth.csv` | `df3fad6d85fcb70383a62f3ca3e1891786a47f1fb0c5c930505e3be21c9f268b` | Rebuilt as CSV from the attached market-directory document (see note below). |
| `Data_Source.txt` | `c3eb8be2e7fd0778e400344991f98e50db16ff1fb38e997d69a9d2013a297378` | Text copy of the attached data-source note. |

> **Note about `wfp_markets_eth.csv`:** the supplied ZIP file
> (`wfp_food_prices_eth.csv.zip`) contained only the price file. The market
> directory was supplied as an attached document, and the CSV in this folder was
> rebuilt from that document. It contains all **327 markets** with the same IDs,
> names, administrative areas and coordinates, but its bytes are not identical to
> the original HDX download, so its SHA-256 differs from the value in
> `Data_Source.txt`. If you have the original `wfp_markets_eth.csv` from the
> course, replace this file and check that its SHA-256 becomes
> `29fa06eb154939881f9e84990fbad54b15bebd75b55b36c62bcb68393e39880e`.

## Data facts used by the project

- The price file has **96 commodity names / 96 commodity_ids** (one-to-one), 153 price series (commodity + unit + price type + currency + flag).
- `priceflag` values in the snapshot: `actual` (64,286), `aggregate` (1,539), `actual,aggregate` (300).
- `unit` values include `100 KG`, `KG`, `Head`, `L`, `Day`, `Unit`, `USD/LCU`.
- `Rice` (commodity_id 52, unit `KG`) is **not** `Rice (imported)` (commodity_id 64).
- All 327 markets in the directory are imported. Price records refer to **129** of these markets.
- 5 price rows (market 3060, Bichena) have blank admin1/admin2/latitude/longitude in the source file; they are stored as `NULL`, never as zero or empty strings.
- Group 3 filter (Rice, KG, Retail, ETB, actual, Harar or Diredawa, 2025-01-01..2025-12-31) selects **23 observations**: 11 at Harar and 12 at Diredawa. Harar has no qualifying observation in July 2025.
- The CSV has no observation ID column. `source_observations.observation_id` is a generated surrogate key; `source_key = 'wfp:' + SHA-256(date|market_id|commodity_id|unit|priceflag|pricetype|currency)` is the deterministic key that prevents duplicates on repeated imports.
- `sql/seed_test_data.sql` adds **synthetic test rows** (year 2030) with `record_origin = 'test'` and `source_key` starting with `TEST:`. These are used only in the disposable test database and must never be mixed with WFP rows.
