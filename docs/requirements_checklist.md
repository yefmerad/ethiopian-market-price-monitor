# Requirements Checklist (from the official Term Project PDF and the project brief)

Status: **met** = implemented and verified in this run; **met with note** = met,
with a documented limitation.

## Project data and Group 3 assignment
- [x] **met** — Commodity Rice (commodity_id 52, not `Rice (imported)` 64), unit `KG` (1 KG), Retail, ETB, price flag `actual`, Harar (3075) and Diredawa (472), 2025-01-01..2025-12-31. Filter in `sql/group3_rule.sql`; verified in `tests/test_group3.py`.
- [x] **met** — Monthly availability for all 12 months, four classifications, missing market (both names when both missing, NULL when both present), source observation IDs, explanation. `evidence/group3_report.txt`: 11 BOTH_MARKETS, 1 DIREDAWA_ONLY (July 2025, missing Harar), 0 HARAR_ONLY, 0 NEITHER_MARKET.
- [x] **met** — Recursive CTE generates the 12 months; missing prices are SQL NULL (never zero, no COALESCE).
- [x] **met** — Edge-case tests: both markets, equal prices, Harar only, Diredawa only, neither, additional missing months. Synthetic rows isolated (`record_origin='test'`, `TEST:` key) in the disposable test database.
- [x] **met** — Evidence for a case: case 1 opened on Diredawa 2025-07-15 (observation 52000) with missing market Harar / July 2025 in the reason; resolved `Follow up`; second case resolved `Keep`; both audited by trigger. `evidence/review_workflow_results.txt`.
- [x] **met** — Group 3 rule integrated into the application as report "Group 3 — Monthly Rice Price Availability: Harar vs Diredawa", extending Report 1 (Price History), with `--trace` to list the 23 source observations.

## Design and import
- [x] **met** — ERD with entities, attributes, PK/FK, cardinalities and participation constraints (`docs/erd.png`, source `docs/erd_source/erd.dot`).
- [x] **met** — One row per core table documented (`docs/data_dictionary.md`).
- [x] **met** — Constraints: PK, FK, UNIQUE, NOT NULL, CHECK, partial unique index for one OPEN case per observation, deferred constraint trigger, append-only triggers, indexes.
- [x] **met** — Normalization: FDs, closures, candidate keys, highest normal form, decomposition, lossless proof, dependency preservation (`docs/normalization.md`).
- [x] **met** — Repeatable import preserving IDs/names/unit/flags; blanks as NULL; imported 327 markets and 66,125 observations, 0 rejected; second import added 0 observations (66,125 duplicates skipped) and preserved 2 review cases, 4 history rows and 2 audit rows; duplicate + invalid rows rejected with reasons (`evidence/import_results.txt`).
- [x] **met with note** — `wfp_food_prices_eth.csv` is the unmodified ZIP file and matches the `Data_Source.txt` SHA-256. The original course market CSV was restored from the supplied course copy, and its SHA-256 now matches the published checksum (documented in `data/README.md`, `evidence/data_checksums.txt`).

## Reports, view and algebra
- [x] **met** — Report 1 Price history (recursive CTE, NULL months, range/market selectable, case status shown).
- [x] **met** — Report 2 Market comparison (difference, EXCEPT excluded months, matched count 11, excluded 1).
- [x] **met** — Report 3 Changes to review (LAG, 10 % threshold documented, consecutive months only, flags stated; June→August not compared because July is missing).
- [x] **met** — Report 4 Coverage (all markets in an area, zero-month markets included, per-flag rows).
- [x] **met** — Joins, aggregation, subquery (LATERAL subqueries in reports 1–3), window function (LAG), recursive query, set operation (EXCEPT), view (`v_price_observations`, `v_open_review_queue`, etc.).
- [x] **met** — Monthly materialized view `mv_monthly_price_summary` with market, commodity, unit, price type, currency, flag, month, observation count, average, min, max; refreshed after each import; rationale documented in `sql/materialized_views.sql` and `docs/architecture.md`.
- [x] **met** — Relational algebra for Group 3 (and Report 2 appendix): selection, projection, join, outer join, EXCEPT; SQL correspondence (`docs/relational_algebra.md`).

## Workflow, audit, concurrency
- [x] **met** — Review workflow: open case with reason and priority; only one OPEN case per observation; duplicate filing returns the existing case; queue high first then oldest; resolve with Keep / Follow up / Insufficient evidence + reason + reviewer + time; history preserved; source prices never changed; report shows case status and decision.
- [x] **met** — Audit written by database trigger in the same transaction; a direct SQL resolution outside the application is audited too (`tests/test_reviews.py`, `evidence/review_workflow_results.txt` Step 10).
- [x] **met** — Concurrency: two sessions resolve the same case; Session B blocked 0.681 s on the row lock, then rejected with SQLSTATE 55000; one resolution, one audit row, one RESOLVED history event (`evidence/concurrency_results.txt`). Method: READ COMMITTED + `SELECT … FOR UPDATE` row lock + status check.
- [x] **met** — Rollback: forced failure `SELECT 1/0` after the write leaves the case OPEN with 0 audit rows and only the OPENED history event (`evidence/rollback_results.txt`; `tests/test_rollback.py`).

## Access control, performance, recovery
- [x] **met** — Roles emp_analyst, emp_reviewer, emp_importer; passwords only in `.env` (git-ignored); `.env.example` provided; SQL role file takes passwords from psql variables. Permission evidence: 28 checks in `evidence/permission_results.txt`.
- [x] **met** — EXPLAIN ANALYZE before/after `idx_observations_market_series_date`: identical 11 rows (same digest); before: Nested Loop + Seq Scan on price_series + Bitmap Heap Scan on source_observations (two single-column indexes, BitmapAnd, 324 rows removed by filter, 167 buffers, 0.673 ms); after: Nested Loop + Seq Scan on price_series (small table, kept by planner) + Index Scan using the new index (14 buffers, 0.214 ms). `evidence/explain_before.txt`, `evidence/explain_after.txt`.
- [x] **met** — pg_dump custom-format backup (3,437,471 bytes) and pg_restore into `ethiopian_market_price_restore`; all compared counts equal (327 markets, 66,125 observations, 2 review cases, 4 history rows, 2 audit rows, materialized view 66,125 rows); review history query identical (`evidence/restore_results.txt`; `tests/test_backup_restore.py`).
- [x] **met** — WAL explanation in `report/final_report.pdf` (Section 10) and the README.
- [x] **met** — Data ethics section (`docs/data_ethics.md`, report Section 11): 327 directory markets vs 129 referenced by price records; 62 of 70 Oromia markets have zero qualifying months in 2025; all required points covered.
- [x] **met** — Technology assessment (`docs/technology_assessment.md`, report Section 12): star schema for monthly price analysis; JSON metadata already implemented.

## Submission artefacts
- [x] **met** — Automated tests: 66 passed in 10 files (`evidence/test_results.txt`).
- [x] **met** — README with complete setup from an empty database, report commands, tests, backup/restore, structure (`README.md`).
- [x] **met** — Final report 3–5 pages (`report/final_report.pdf`, page count checked in `scripts/build_report.py`).
- [x] **met with note** — Presentation (`presentation/final_presentation.pptx`) with 13 slides and speaker notes (`presentation/speaker_notes.md`). The file was validated by reloading it with python-pptx (slide count, titles, notes). It was **not** rendered to images because no presentation renderer is available in the build environment; open it in PowerPoint/LibreOffice to check the visual layout.
- [x] **met** — Individual contribution template and contribution matrix with placeholders; no member names invented (`docs/individual_contributions_template.md`, `docs/contribution_matrix.md`).
- [x] **met** — Traceability matrix (`docs/traceability_matrix.md`).
- [x] **met** — No secrets committed: `.env` is git-ignored; only `.env.example` with placeholders is tracked; `sql/roles.sql` contains no passwords.

## Environment notes
- PostgreSQL 16.16 was installed without root through micromamba (conda-forge) in this workspace because the machine had no PostgreSQL server and no sudo. On a normal machine, use the Docker Compose file or a local PostgreSQL 14+ installation.
- `docker-compose.yml` was not executed here (no Docker in the environment); the SQL and Python steps it wraps were executed directly.
- The GUI interactive menu was not driven by an automated script (it needs a terminal); its commands share the same handler functions that the tests and evidence scripts call.
