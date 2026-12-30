# Architecture

## Overview

```
              data/wfp_food_prices_eth.csv   data/wfp_markets_eth.csv
                               |                     |
                               v                     v
  employee   +--------------------------------------------------------+
  (CLI) ---> |  Python 3.12 / psycopg 3 application (src/)            |
             |  main.py  config.py  db.py  validation.py  importer.py |
             |  reports.py  group3.py  reviews.py  formatting.py      |
             +------+--------------------+----------------------+-----+
                    | importer role      | analyst role         | reviewer role
                    v                    v                      v
             +--------------------------------------------------------+
             |              PostgreSQL 16 database                     |
             |  tables + constraints + indexes + views + triggers     |
             |  functions (reports, group 3, review workflow)         |
             |  materialized view mv_monthly_price_summary            |
             +--------------------------------------------------------+
```

The application is a thin, modular command-line client. Business rules that
must always hold (duplicate prevention, one open case per observation, audit on
resolution, immutability of resolutions/audit, parameter validation, report
logic) live in PostgreSQL functions, constraints and triggers, so they also
hold for SQL run outside the Python code.

## Modules

| File | Responsibility |
| --- | --- |
| `src/config.py` | Reads `.env` / environment; builds `Settings` with one `DbConfig` per role; Group 3 constants. |
| `src/db.py` | Connections (dict rows), query helpers, psql runner, ordered list of SQL files (`apply_schema`). |
| `src/validation.py` | Strict CSV row validation (`RowRejected` with reason), natural-key hashing (`wfp:<sha256>`), `TEST:` key helper. |
| `src/importer.py` | `Importer` / `run_import`: validates markets and observations, inserts with `ON CONFLICT DO NOTHING`, logs batch and rejections, refreshes the materialized view, all in one transaction. |
| `src/reports.py` | `Series` value object and wrappers for the four report functions; input validation; `resolve_market` / `resolve_series`. |
| `src/group3.py` | Group 3 monthly availability and trace wrappers, summary counts and text formatting. |
| `src/reviews.py` | Review workflow wrappers (`open_case`, `resolve_case`, `open_queue`, `review_history`, `get_case`) and input validation. |
| `src/formatting.py` | Plain-text table renderer (NULL is always shown as `NULL`). |
| `src/main.py` | Argument parser, subcommands, guarded error handling, interactive menu. |

## SQL files (applied in this order)

| Order | File | Content |
| --- | --- | --- |
| 1 | `sql/schema.sql` | Tables, PK/FK/UNIQUE/CHECK/NOT NULL constraints, comments. |
| 2 | `sql/constraints.sql` | Partial unique index (one open case per observation), unique audit per case, deferred constraint trigger (resolved case must have an audit). |
| 3 | `sql/indexes.sql` | FK, date, market, queue and composite performance indexes. |
| 4 | `sql/views.sql` | `v_price_observations`, `v_open_review_queue`, `v_latest_case_per_observation`, `v_review_history`. |
| 5 | `sql/materialized_views.sql` | `mv_monthly_price_summary` + `refresh_monthly_summary()`. |
| 6 | `sql/audit_trigger.sql` | History and audit triggers, immutability guards. |
| 7 | `sql/review_workflow.sql` | `open_review_case()` and `resolve_review_case()` (SECURITY DEFINER). |
| 8 | `sql/reports.sql` | Reports 1–4 functions. |
| 9 | `sql/group3_rule.sql` | `report_group3_monthly()` and `report_group3_trace()`. |
| 10 | `sql/roles.sql` | Roles, passwords (psql variables), least-privilege grants. |
| - | `sql/seed_test_data.sql` | Synthetic 2030 fixtures (`record_origin='test'`, `TEST:` keys) for the disposable test database only. |

## Import flow (one transaction)

1. `INSERT INTO import_batches` (RUNNING) → `batch_id`.
2. Read markets CSV: validate each row; invalid rows go to `import_rejections`;
   valid rows `INSERT … ON CONFLICT (market_id) DO NOTHING`. Build the
   `market_id → market` directory from the table.
3. Read prices CSV: validate each row against the directory and numeric rules;
   invalid rows go to `import_rejections` with line number and reason. For
   valid rows, ensure `commodities`, `price_flags`, `price_series` exist
   (cached; conflicting names are rejected).
4. `COPY` accepted rows into a transaction-local staging table.
5. Count keys already present; `INSERT INTO source_observations … SELECT …
   ON CONFLICT (source_key) DO NOTHING`; inserted = row count; skipped =
   staged − inserted (existing + repeated in file).
6. Update the batch counts and status COMPLETED; call
   `refresh_monthly_summary()`; `COMMIT`.
7. On any error: `ROLLBACK`, then log a FAILED batch in a new transaction and
   re-raise.

## Review flow

```
reviewer --open_review_case()--> INSERT review_cases (partial unique index blocks duplicates)
                                    |
                                    +--> trigger: INSERT review_case_history (OPENED)
reviewer --resolve_review_case()--> SELECT ... FOR UPDATE; check status = OPEN
                                    +--> UPDATE review_cases SET status='RESOLVED', ...
                                            |
                                            +--> trigger: INSERT review_audit
                                            +--> trigger: INSERT review_case_history (RESOLVED)
                                            +--> deferred trigger at COMMIT: exactly one audit exists
```

- Isolation: default READ COMMITTED with row lock via `SELECT … FOR UPDATE`.
- `open_review_case`, `resolve_review_case` are SECURITY DEFINER (owner
  `postgres`), so the reviewer role needs EXECUTE only.
- Review functions never update `source_observations`.

## Reporting flow

Reports are SQL functions called with bound parameters (`%s`) through psycopg;
the analyst role has SELECT + EXECUTE only. Report functions read through the
`v_price_observations` view, generate calendar months with recursive CTEs, use
`EXCEPT` for excluded months, `LAG` for consecutive-month changes, `FILTER`
aggregation for per-market/per-flag numbers, and `LEFT JOIN LATERAL` to attach
the latest review case status and decision. The materialized view serves as the
pre-aggregated monthly summary that is refreshed after each import.

## Security model

- Three login roles with least privilege (`emp_importer`, `emp_analyst`,
  `emp_reviewer`), passwords in `.env` only; `.env` is git-ignored.
- `PUBLIC` privileges revoked on schema objects; grants are explicit.
- Audit and history are append-only at trigger level, so even the table owner
  cannot silently change them.
- Synthetic test rows are separable by `record_origin='test'` and a `TEST:`
  source-key prefix enforced with a CHECK constraint.

## Testing architecture

`tests/conftest.py` rebuilds a disposable test database
(`PG_TEST_DATABASE`) on each pytest session: drop/create → apply SQL files →
create roles → import the real snapshot as `emp_importer` → load
`sql/seed_test_data.sql` (2030 synthetic fixtures). Tests connect as admin,
analyst, reviewer and importer roles as needed. The real database
(`PGDATABASE`) is never touched by pytest. The suite has 66 tests in 10 files.
