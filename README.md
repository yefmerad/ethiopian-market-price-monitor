# Ethiopian Market Price Monitor

**CS2030 Database Systems — Fall 2026 — Section A, Group 3**

A PostgreSQL 16 database and Python command-line application that monitors
Ethiopian food prices from the World Food Programme (WFP) snapshot. It imports
the supplied WFP market and price CSV files, answers the four analyst reports,
implements the Group 3 rule (**Monthly Rice Price Availability: Harar vs
Diredawa, 2025**), and runs a review-case workflow with a trigger-written audit
trail, least-privilege roles, a materialized view, performance measurement and
backup/restore verification.

- **Group 3 assignment:** Commodity `Rice` (1 KG, stored as unit `KG`), `Retail`
  prices in `ETB`, price flag `actual`, markets `Harar` and `Diredawa`, January
  2025 to December 2025.
- **Actual result:** 12 months classified: **11 BOTH_MARKETS**, **1
  DIREDAWA_ONLY** (July 2025: Harar has no qualifying observation, Diredawa
  price 150 ETB), 0 HARAR_ONLY, 0 NEITHER_MARKET. 23 source observations: 11
  Harar, 12 Diredawa. See `evidence/group3_report.txt`.
- **Tests:** 66 automated tests in 10 files, all passing (`evidence/test_results.txt`).

---

## 1. Repository structure

```
.
├── README.md                     this file
├── requirements.txt              Python dependencies
├── pytest.ini                    pytest configuration (pythonpath = .)
├── .env.example                  environment template (copy to .env)
├── .gitignore                    ignores .env, .venv, .tools, dumps
├── docker-compose.yml            optional PostgreSQL 16 container
├── data/
│   ├── README.md                 provenance, checksums, data facts
│   ├── Data_Source.txt           attribution, license, original checksums
│   ├── wfp_food_prices_eth.csv   66,125 WFP price observations (unmodified ZIP file)
│   └── wfp_markets_eth.csv       327 markets (rebuilt from the attached document, see data/README.md)
├── sql/
│   ├── schema.sql                tables, keys, CHECK constraints, comments
│   ├── constraints.sql           partial unique index, unique audit, deferred constraint trigger
│   ├── indexes.sql               report, lookup and queue indexes
│   ├── views.sql                 report and review views
│   ├── materialized_views.sql    mv_monthly_price_summary + refresh_monthly_summary()
│   ├── audit_trigger.sql         history/audit triggers and immutability guards
│   ├── review_workflow.sql       open_review_case(), resolve_review_case()
│   ├── reports.sql               Reports 1–4 functions
│   ├── group3_rule.sql           Group 3 monthly classification + trace functions
│   ├── roles.sql                 roles + least-privilege grants (psql variables for passwords)
│   └── seed_test_data.sql        synthetic 2030 fixtures (record_origin='test') for the test DB only
├── src/
│   ├── main.py                   CLI and interactive menu
│   ├── config.py                 .env loading, DbConfig/Settings, GROUP3 constants
│   ├── db.py                     connections, query helpers, psql runner, apply_schema
│   ├── validation.py             CSV row validation, source-key hashing
│   ├── importer.py               repeatable, idempotent import
│   ├── reports.py                report functions wrappers (bound parameters)
│   ├── group3.py                 Group 3 report and trace
│   ├── reviews.py                review workflow wrappers
│   ├── formatting.py             text table renderer (NULL shown as NULL)
│   └── __init__.py
├── tests/                        66 pytest tests (see section 7)
├── scripts/
│   ├── setup_db.py               reset/create database, apply SQL, create roles
│   ├── evidence_main.py          import + review + Group 3 + reports + checksums evidence
│   ├── evidence_test_db.py       permission, concurrency and rollback evidence (disposable DB)
│   ├── perf_index_test.py        EXPLAIN ANALYZE before/after the composite index
│   ├── backup_restore.py         pg_dump / pg_restore verification
│   ├── make_erd.py               renders docs/erd.png
│   ├── build_report.py           builds report/final_report.pdf from the evidence files
│   └── build_presentation.py     builds presentation/final_presentation.pptx
├── docs/
│   ├── erd.png                   ERD image
│   ├── erd_source/erd.dot        ERD source (Graphviz DOT)
│   ├── normalization.md          FDs, closures, candidate keys, BCNF proof, lossless decomposition
│   ├── relational_algebra.md     RA for the Group 3 rule + SQL mapping (Report 2 appendix)
│   ├── data_dictionary.md        tables, views, functions, triggers, roles
│   ├── architecture.md           components, data flow, security, testing architecture
│   ├── user_guide.md             commands, examples, error handling
│   ├── data_ethics.md            coverage, missing prices, provenance, permissions, test data
│   ├── technology_assessment.md  later-lecture technique assessment (star schema)
│   ├── traceability_matrix.md    requirement → file → test → evidence
│   ├── requirements_checklist.md checklist against the official PDF, with status
│   ├── individual_contributions_template.md
│   └── contribution_matrix.md    fill in real names (placeholders only)
├── evidence/                     genuine outputs of this run
│   ├── import_results.txt        first import, second import, duplicate/invalid rows
│   ├── group3_report.txt         Group 3 report + trace
│   ├── reports_results.txt       Reports 1–4 actual outputs
│   ├── review_workflow_results.txt  open, duplicate filing, queue, resolve, history, audit
│   ├── concurrency_results.txt   two sessions resolving the same case
│   ├── rollback_results.txt      forced failure after a write
│   ├── permission_results.txt    role-by-role permission checks
│   ├── explain_before.txt        EXPLAIN ANALYZE before the index
│   ├── explain_after.txt         EXPLAIN ANALYZE after the index
│   ├── restore_results.txt       pg_dump / pg_restore comparison
│   ├── data_checksums.txt        SHA-256 of the data files
│   └── test_results.txt          pytest -v output (66 passed)
├── report/final_report.pdf       3–5 page project report
├── presentation/
│   ├── final_presentation.pptx   13-slide presentation with speaker notes
│   └── speaker_notes.md          speaking script
└── backups/                      local pg_dump file (git-ignored)
```

## 2. Prerequisites

- Python 3.11+ (tested on 3.12).
- PostgreSQL 14+ (tested on 16.16) with `psql`, `pg_dump`, `pg_restore`
  available on `PATH`, or `PG_BIN` set in `.env` to the folder that contains them.
- An administrator PostgreSQL login that can create databases and roles
  (`PG_ADMIN_USER` / `PG_ADMIN_PASSWORD`).

### Starting PostgreSQL

Option A — Docker (recommended on a normal laptop):

```bash
cp .env.example .env        # set real passwords
docker compose up -d        # PostgreSQL 16 on localhost:5432
```

Option B — existing PostgreSQL server: make sure it accepts TCP connections on
`PGHOST:PGPORT` with password authentication (scram-sha-256) and that the admin
user can `CREATE DATABASE` and `CREATE ROLE`.

## 3. Setup from an empty database

```bash
# 1. Python environment
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Configuration (never commit .env)
cp .env.example .env
#    edit .env: PGHOST, PGPORT, PGDATABASE, PG_ADMIN_USER, PG_ADMIN_PASSWORD,
#    PG_IMPORTER_PASSWORD, PG_ANALYST_PASSWORD, PG_REVIEWER_PASSWORD, optional PG_BIN

# 3. Create the database, all SQL objects and the three roles, then refresh the materialized view
python scripts/setup_db.py

# 4. Import the supplied snapshot (role emp_importer)
python -m src.main import
```

`scripts/setup_db.py` drops and recreates `PGDATABASE` (use `--keep` to only
create it when missing and apply the SQL files), applies `sql/schema.sql`,
`constraints.sql`, `indexes.sql`, `views.sql`, `materialized_views.sql`,
`audit_trigger.sql`, `review_workflow.sql`, `reports.sql`, `group3_rule.sql`,
then runs `sql/roles.sql` with the passwords from `.env`, and refreshes the
materialized view.

Expected import result on the course snapshot:

```
Markets read : 327   inserted: 327   rejected: 0
Prices read  : 66125 inserted: 66125 duplicates skipped: 0 rejected: 0
Materialized view : Refreshed mv_monthly_price_summary: 66125 rows ...
```

> **Data note:** the supplied ZIP contained only `wfp_food_prices_eth.csv`. The
> market file `data/wfp_markets_eth.csv` was rebuilt from the attached market
> directory document (all 327 rows). Its SHA-256 therefore differs from the
> original download checksum in `Data_Source.txt`; `data/README.md` and
> `evidence/data_checksums.txt` explain this.

## 4. Using the CLI

```bash
python -m src.main --help
python -m src.main interactive          # menu
```

| Command | Role | Example |
| --- | --- | --- |
| `import` | importer | `python -m src.main import` |
| `history` | analyst | `python -m src.main history --market Harar --from 2025-01-01 --to 2025-12-31` |
| `compare` | analyst | `python -m src.main compare --market1 Harar --market2 Diredawa` |
| `changes` | analyst | `python -m src.main changes --market Harar --threshold 10` |
| `coverage` | analyst | `python -m src.main coverage --area Harari --flags actual,aggregate` |
| `group3` | analyst | `python -m src.main group3 --trace` |
| `open-case` | reviewer | `python -m src.main open-case --observation-id 52000 --priority high --reviewer reviewer_demo --reason "..."` |
| `queue` | reviewer | `python -m src.main queue` |
| `resolve` | reviewer | `python -m src.main resolve --case-id 1 --decision "Follow up" --reviewer reviewer_demo --reason "..."` |
| `case-history` | analyst | `python -m src.main case-history` |
| `markets` / `series` | analyst | `python -m src.main markets --area Harari` |

All report commands default to the Group 3 series (commodity_id 52 Rice, unit
KG, Retail, ETB, actual) and range 2025-01-01..2025-12-31. All user input is
passed to PostgreSQL as bound parameters (`%s`). See `docs/user_guide.md` for
output descriptions and examples.

## 5. Reports in PostgreSQL

| Report | SQL function | Notes |
| --- | --- | --- |
| 1 Price history | `report_price_history(market_id, commodity_id, unit, pricetype, currency, priceflag, from, to)` | Recursive CTE months; missing prices NULL; shows latest case status/decision. |
| 2 Market comparison | `report_market_comparison(...)`, `report_market_comparison_excluded(...)` | First minus second for matched months; excluded months with `EXCEPT`; matched count. |
| 3 Changes to review | `report_price_changes(market_id, commodity_id, unit, pricetype, currency, priceflags[], from, to, threshold_pct)` | `LAG` window; consecutive months only; default threshold 10 %. |
| 4 Coverage | `report_coverage(admin1, commodity_id, unit, pricetype, currency, priceflags[], from, to)` | All markets in area, zero-month markets included, one row per flag. |
| Group 3 | `report_group3_monthly(year := 2025, …)`, `report_group3_trace(year := 2025, …)` | 12 month rows; classification; missing market; observation IDs; explanation; trace. |

The pre-aggregated monthly summary is `mv_monthly_price_summary` (refreshed by
`refresh_monthly_summary()` after each successful import).

## 6. Review workflow

- `open_review_case(observation_id, reason, priority, opened_by)` files an OPEN
  case. A partial unique index allows only one OPEN case per observation; a
  second filing returns the existing case with `created = false`.
- Queue order: high priority first, then oldest case first (`v_open_review_queue`).
- `resolve_review_case(case_id, decision, resolution_reason, reviewer)` locks
  the case row (`SELECT … FOR UPDATE`, READ COMMITTED), accepts exactly one of
  `Keep`, `Follow up`, `Insufficient evidence`, and updates the case. Triggers
  write `review_audit` and the `RESOLVED` history row in the same transaction.
- Resolved cases, history and audit rows are immutable (triggers + privileges).
  Review actions never change `source_observations`.
- A resolution made directly with SQL outside the application is still audited
  by the trigger.

## 7. Running the tests

```bash
python -m pytest -v
```

The suite recreates the disposable test database `PG_TEST_DATABASE`
(default `ethiopian_market_price_test`), applies all SQL files, imports the
real snapshot as `emp_importer`, loads synthetic 2030 fixtures from
`sql/seed_test_data.sql`, and runs 66 tests. The real database is not touched.
`pg_dump`/`pg_restore` must be on `PATH` or `PG_BIN` for `test_backup_restore.py`.

| File | Focus |
| --- | --- |
| `tests/test_import.py` | first import counts, second import idempotency + review preservation, duplicate/invalid rows |
| `tests/test_reports.py` | Reports 1–4, range validation, market/series resolution |
| `tests/test_group3.py` | Group 3 on real 2025 data: 12 months, 11 BOTH + 1 DIREDAWA_ONLY, trace |
| `tests/test_missing_data.py` | synthetic edge cases: both, equal, Harar only, Diredawa only, neither, extra missing |
| `tests/test_reviews.py` | filing, duplicate open, queue order, 3 decisions, trigger audit, immutability, report status |
| `tests/test_concurrency.py` | two concurrent resolutions: one commits, one audit |
| `tests/test_rollback.py` | forced failure after write rolls back resolution and audit |
| `tests/test_permissions.py` | analyst/reviewer/importer privileges |
| `tests/test_materialized_view.py` | view content, grain, refresh after new data |
| `tests/test_backup_restore.py` | pg_dump → pg_restore round trip, counts, review history |

## 8. Regenerating the evidence, performance comparison and backup

```bash
python scripts/setup_db.py                       # clean main database
python scripts/evidence_main.py                  # import x3, review workflow, Group 3, reports, checksums
python scripts/perf_index_test.py                # evidence/explain_before.txt and explain_after.txt
python scripts/backup_restore.py                 # backup, restore to <PGDATABASE>_restore, compare
python scripts/evidence_test_db.py               # permissions, concurrency, rollback (disposable DB)
python -m pytest -v > evidence/test_results.txt  # full test run
```

## 9. Backup and restore

```bash
# Backup the populated database (custom format)
pg_dump -h "$PGHOST" -p "$PGPORT" -U "$PG_ADMIN_USER" -d ethiopian_market_price -Fc -f backups/ethiopian_market_price.dump

# Create a second database and restore
psql -h "$PGHOST" -U "$PG_ADMIN_USER" -d postgres -c 'CREATE DATABASE ethiopian_market_price_restore;'
pg_restore -h "$PGHOST" -p "$PGPORT" -U "$PG_ADMIN_USER" -d ethiopian_market_price_restore --no-owner --exit-on-error backups/ethiopian_market_price.dump
```

`scripts/backup_restore.py` automates this and compares row counts (markets,
observations, review cases, history, audit, batches, materialized view) and the
same review-history query in both databases. Result of this run:
`evidence/restore_results.txt` — all equal.

**WAL in one paragraph:** PostgreSQL writes every change to the write-ahead log
(WAL) and flushes it at commit before the data pages are written. If the server
crashes after a review resolution commits, recovery replays the WAL from the
last checkpoint: the case update, the `RESOLVED` history row and the audit row
are all in the same transaction and therefore in the same WAL records, so they
are either all present or all absent after recovery. A crash before commit
leaves no committed record; a crash after commit loses nothing.

## 10. Group 3 SQL rule (core query)

```sql
-- sql/group3_rule.sql: report_group3_monthly(year := 2025)
-- Rice (52), unit KG, Retail, ETB, actual, Harar (3075) and Diredawa (472)
WITH RECURSIVE months AS (
    SELECT DATE '2025-01-01' AS month
    UNION ALL
    SELECT (month + INTERVAL '1 month')::date FROM months WHERE month < DATE '2025-12-01'
) ...
```

For each month the function returns prices (NULL when missing), availability,
classification (`BOTH_MARKETS`, `HARAR_ONLY`, `DIREDAWA_ONLY`,
`NEITHER_MARKET`), missing market (`Harar`, `Diredawa`, `Harar, Diredawa`, or
NULL), observation IDs, current review case status/decision and an explanation.
See `docs/relational_algebra.md` for the relational algebra of the same query.

## 11. Data source and attribution

- **World Food Programme (WFP)**, WFP Price Database, distributed through the
  **Humanitarian Data Exchange (HDX)**.
- Dataset catalog: <https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia>
- License: **Creative Commons Attribution 3.0 IGO (CC BY 3.0 IGO)** —
  <https://creativecommons.org/licenses/by/3.0/igo/legalcode>
- Snapshot: course copies retrieved 2026-11-28 (`data/Data_Source.txt`).
  The project does not download newer data. Any derived table or report in this
  repository is a transformation of the supplied snapshot; changes are limited
  to validation, key generation and aggregation, and are documented in
  `data/README.md` and `evidence/data_checksums.txt`.

## 12. Documentation map

- ERD: `docs/erd.png` (source `docs/erd_source/erd.dot`)
- Normalization proof: `docs/normalization.md`
- Relational algebra: `docs/relational_algebra.md`
- Data dictionary: `docs/data_dictionary.md`
- Architecture: `docs/architecture.md`
- User guide: `docs/user_guide.md`
- Data ethics: `docs/data_ethics.md`
- Technology assessment: `docs/technology_assessment.md`
- Traceability matrix: `docs/traceability_matrix.md`
- Requirements checklist: `docs/requirements_checklist.md`
- Individual contribution template / matrix: `docs/individual_contributions_template.md`, `docs/contribution_matrix.md`
- Final report: `report/final_report.pdf`
- Presentation: `presentation/final_presentation.pptx`, `presentation/speaker_notes.md`
- Evidence: `evidence/`
