# Data Dictionary

Database: PostgreSQL 16. Schema: `public`. All objects are created by the SQL
files listed in `README.md` / `src/db.py` (`SCHEMA_SQL_FILES`).

## Tables

### `price_flags` - one distinct source `priceflag` value
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `priceflag` | TEXT | PK | Source value, e.g. `actual`, `aggregate`, `actual,aggregate`. |
| `description` | TEXT | NULL | Optional human note. |

### `markets` - one row per market in the WFP market directory (327 rows)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `market_id` | INTEGER | PK, > 0 | Original WFP market ID (Harar 3075, Diredawa 472). |
| `market` | TEXT | NOT NULL, not blank | Original market name. |
| `countryiso3` | CHAR(3) | NOT NULL, `^[A-Z]{3}$` | ISO3 country code (`ETH`). |
| `admin1` | TEXT | NULL | First-level administrative area (source blank → NULL). |
| `admin2` | TEXT | NULL | Second-level area (source blank → NULL). |
| `latitude` | NUMERIC(9,6) | NULL, −90..90 | Coordinate (source blank → NULL). |
| `longitude` | NUMERIC(9,6) | NULL, −180..180 | Coordinate (source blank → NULL). |

### `commodities` - one row per commodity (96 rows)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `commodity_id` | INTEGER | PK, > 0 | Original WFP commodity ID (Rice = 52, Rice (imported) = 64). |
| `commodity` | TEXT | NOT NULL, UNIQUE, not blank | Original commodity name. |
| `category` | TEXT | NOT NULL, not blank | Source category (e.g. `cereals and tubers`). |

### `price_series` - one commodity + unit + price type + currency + flag (153 rows)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `series_id` | INTEGER | PK, identity | Surrogate key. |
| `commodity_id` | INTEGER | FK → `commodities`, NOT NULL | Commodity of the series. |
| `unit` | TEXT | NOT NULL, not blank | Source unit value (`KG`, `100 KG`, `L`, `Head`, ...). |
| `pricetype` | TEXT | NOT NULL, not blank | `Retail` or `Wholesale`. |
| `currency` | CHAR(3) | NOT NULL, `^[A-Z]{3}$` | Currency code (`ETB`). |
| `priceflag` | TEXT | FK → `price_flags`, NOT NULL | Source flag. |
| - | - | UNIQUE (`commodity_id`, `unit`, `pricetype`, `currency`, `priceflag`) | Natural key of a series. |

### `import_batches` - one row per import run
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `batch_id` | BIGINT | PK, identity | Run identifier. |
| `started_at`, `finished_at` | TIMESTAMPTZ | `finished_at` NOT NULL unless RUNNING | Run timing. |
| `status` | TEXT | CHECK `RUNNING|COMPLETED|FAILED` | Result of the run. |
| `imported_by` | TEXT | NOT NULL, default `current_user` | Database role that ran the import. |
| `prices_file`, `markets_file` | TEXT | NULL | Source file names. |
| `prices_sha256`, `markets_sha256` | CHAR(64) | hex CHECK | SHA-256 of each source file. |
| `rows_read_prices`, `rows_read_markets` | INTEGER | ≥ 0 | CSV data rows read. |
| `markets_inserted`, `markets_skipped`, `markets_rejected` | INTEGER | ≥ 0 | Market row outcome. |
| `observations_inserted`, `observations_duplicate`, `observations_rejected` | INTEGER | ≥ 0 | Observation outcome (`duplicate` = skipped by the unique source key). |
| `error_message` | TEXT | NULL | Failure reason. |
| `metadata` | JSONB | NOT NULL default `{}` | JSON import metadata (source, snapshot date, purpose). |

### `import_rejections` - one row per rejected CSV record
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `rejection_id` | BIGINT | PK | Identifier. |
| `batch_id` | BIGINT | FK → `import_batches` ON DELETE CASCADE | Import run. |
| `source_file` | TEXT | NOT NULL, not blank | File that contained the record. |
| `line_number` | INTEGER | NULL, > 0 | Line in the file (header = line 1). |
| `record` | JSONB | NOT NULL | The original record as read from the CSV. |
| `reason` | TEXT | NOT NULL, not blank | Why it was rejected. |

### `source_observations` - one accepted WFP price observation (66,125 WFP rows + synthetic test rows)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `observation_id` | BIGINT | PK, identity | Generated observation identifier (the CSV has no ID column). |
| `source_key` | TEXT | NOT NULL, UNIQUE, `^(wfp:[0-9a-f]{64}|TEST:[A-Za-z0-9:_.-]+)$` | `wfp:` + SHA-256 of the natural key, or `TEST:…` for synthetic fixtures. |
| `obs_date` | DATE | NOT NULL | Source date (all source rows fall on day 15). |
| `market_id` | INTEGER | FK → `markets` ON DELETE RESTRICT, NOT NULL | Market of the observation. |
| `series_id` | INTEGER | FK → `price_series` ON DELETE RESTRICT, NOT NULL | Series of the observation. |
| `price` | NUMERIC(12,2) | NOT NULL, CHECK > 0 | Recorded source price in the currency and unit of the series (no conversion). |
| `usdprice` | NUMERIC(12,4) | NULL, CHECK > 0 | Recorded USD value; never used for calculations. |
| `import_batch_id` | BIGINT | FK → `import_batches` ON DELETE RESTRICT, NOT NULL | Import run that loaded the row. |
| `record_origin` | TEXT | NOT NULL, CHECK `wfp|test`, default `wfp` | Distinguishes WFP source rows from synthetic test rows. |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | Insert time. |
| - | - | CHECK `(record_origin='test') = (source_key LIKE 'TEST:%')` | Test rows always carry the `TEST:` prefix and WFP rows never do. |

### `review_cases` - one review case on one source observation
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `case_id` | BIGINT | PK, identity | Case identifier. |
| `observation_id` | BIGINT | FK → `source_observations` ON DELETE RESTRICT, NOT NULL | Observation under review. |
| `opened_by` | TEXT | NOT NULL, not blank | Reviewer name. |
| `opened_at` | TIMESTAMPTZ | NOT NULL, default now() | Filing time. |
| `reason` | TEXT | NOT NULL, not blank | Why the case was opened. |
| `priority` | TEXT | CHECK `high|normal` | Queue priority. |
| `status` | TEXT | CHECK `OPEN|RESOLVED`, default `OPEN` | Current state. |
| `resolved_by`, `resolved_at` | TEXT / TIMESTAMPTZ | NULL while OPEN, NOT NULL when RESOLVED | Reviewer and time of resolution. |
| `decision` | TEXT | NULL or `Keep|Follow up|Insufficient evidence` | Resolution decision. |
| `resolution_reason` | TEXT | NULL while OPEN, NOT NULL not blank when RESOLVED | Why the decision was taken. |
| - | - | CHECK `chk_case_resolution` | OPEN has no resolution fields; RESOLVED has all of them. |
| - | - | partial UNIQUE (`observation_id`) WHERE `status='OPEN'` | At most one OPEN case per observation. |

### `review_case_history` - one event in the life of a case (append-only)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `history_id` | BIGINT | PK, identity | Event identifier. |
| `case_id` | BIGINT | FK → `review_cases` ON DELETE RESTRICT | Case. |
| `action` | TEXT | CHECK `OPENED|RESOLVED` | Event type. |
| `actor` | TEXT | NOT NULL, not blank | Reviewer who caused the event. |
| `action_at` | TIMESTAMPTZ | NOT NULL | Event time. |
| `priority`, `reason`, `decision`, `details` | TEXT | NULL | Event snapshot. Written only by triggers. |

### `review_audit` - one audit record per resolved case (append-only, trigger-written)
| Column | Type | Constraints | Meaning |
| --- | --- | --- | --- |
| `audit_id` | BIGINT | PK, identity | Audit identifier. |
| `case_id` | BIGINT | FK → `review_cases`, UNIQUE | One audit record per case. |
| `observation_id` | BIGINT | FK → `source_observations` | Copied from the case for direct lookups. |
| `reviewer` | TEXT | NOT NULL, not blank | Resolving reviewer. |
| `decision` | TEXT | CHECK (3 decisions) | Decision. |
| `resolution_reason` | TEXT | NOT NULL, not blank | Resolution reason. |
| `audited_at` | TIMESTAMPTZ | NOT NULL | Time of the audit (= resolution time). |

## Views

| View | One row represents | Used by |
| --- | --- | --- |
| `v_price_observations` | One observation with market, commodity and series names. | All report functions, Group 3, review views. |
| `v_open_review_queue` | One OPEN review case, ordered: high priority first, then oldest case first (`queue_position`, `priority_rank`). | Review queue command. |
| `v_latest_case_per_observation` | The most relevant case of each observation that has a case (OPEN first, else latest). | `report_group3_trace`, status lookups. |
| `v_review_history` | One OPENED/RESOLVED event with observation details, current case status and audit id. | Review history command, backup/restore comparison. |

## Materialized view

`mv_monthly_price_summary` - one row per month × market × series × record_origin:
`month, market_id, market, admin1, commodity_id, commodity, category, unit, pricetype,
currency, priceflag, record_origin, observation_count, avg_price, min_price, max_price`.
Unique index on the grain. Refreshed by `refresh_monthly_summary()` after each
successful import. Months with no observation have no row (never a zero row).

## Functions

| Function | Purpose |
| --- | --- |
| `refresh_monthly_summary()` | Full refresh of the materialized view; executable by `emp_importer`. |
| `open_review_case(observation_id, reason, priority, opened_by)` | Creates an OPEN case, or returns the existing OPEN case for that observation (`created = false`). |
| `resolve_review_case(case_id, decision, resolution_reason, reviewer)` | Resolves one OPEN case (`SELECT … FOR UPDATE`); the trigger writes history and audit in the same transaction. |
| `report_price_history(market_id, commodity_id, unit, pricetype, currency, priceflag, from, to)` | Report 1: recursive calendar months with NULL prices. |
| `report_market_comparison(…, market1_id, market2_id, …)` | Report 2: matched months with first − second. |
| `report_market_comparison_excluded(…)` | Report 2: excluded months via `EXCEPT`. |
| `report_price_changes(market_id, commodity_id, unit, pricetype, currency, priceflags[], from, to, threshold_pct)` | Report 3: consecutive-month changes using `LAG`. |
| `report_coverage(admin1, commodity_id, unit, pricetype, currency, priceflags[], from, to)` | Report 4: coverage per market and price flag. |
| `report_group3_monthly(year, …)` | Group 3: 12-month classification Harar vs Diredawa. |
| `report_group3_trace(year, …)` | Group 3: the source observations behind the report, with review status. |

## Trigger functions

| Trigger function | Table / timing | Effect |
| --- | --- | --- |
| `fn_review_case_opened_history()` | `review_cases` AFTER INSERT | Writes an `OPENED` history row. |
| `fn_review_case_guard_update()` | `review_cases` BEFORE UPDATE | Blocks edits of open cases and any change of resolved cases (SQLSTATE 55000). |
| `fn_review_case_resolution_audit()` | `review_cases` AFTER UPDATE OF status | Writes `review_audit` + `RESOLVED` history row when status changes OPEN → RESOLVED. |
| `fn_review_case_no_delete()` | `review_cases` BEFORE DELETE | Blocks deletion of review cases. |
| `fn_review_append_only()` | `review_case_history`, `review_audit` BEFORE UPDATE OR DELETE | Blocks update/delete of history and audit rows. |
| `fn_check_resolved_case_has_audit()` | `review_cases` deferred constraint trigger | At commit, a RESOLVED case must have exactly one audit row. |

## Database roles

| Role | Privileges |
| --- | --- |
| `emp_importer` | SELECT/INSERT on source tables and import logs; INSERT/UPDATE on `import_batches`; EXECUTE `refresh_monthly_summary()`. No review access, no UPDATE/DELETE on observations. |
| `emp_analyst` | SELECT on all tables/views (reports, observations, case status, audit); EXECUTE on report functions only. No writes anywhere. |
| `emp_reviewer` | SELECT on observations, views and review tables; EXECUTE `open_review_case`, `resolve_review_case`. No direct INSERT/UPDATE/DELETE privileges. |
| `postgres` (admin) | Setup and tests only. |
