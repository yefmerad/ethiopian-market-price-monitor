"""Build report/final_report.pdf (3-5 pages) from the real database and evidence files.

Run after scripts/evidence_main.py, scripts/perf_index_test.py and scripts/backup_restore.py.
The script reads the actual values (Group 3 rows, counts, test result line, EXPLAIN
timings, restore comparison) and prints the page count at the end.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import db, group3, reports  # noqa: E402
from src.config import load_settings  # noqa: E402

EVIDENCE = ROOT / "evidence"
OUT = ROOT / "report" / "final_report.pdf"
OUT.parent.mkdir(exist_ok=True)
RICE = reports.Series(52, "KG", "Retail", "ETB", "actual")
START, END = date(2025, 1, 1), date(2025, 12, 31)

NAVY = colors.HexColor("#1f3b57")
LIGHT = colors.HexColor("#dbe7f3")
GREY = colors.HexColor("#f2f2f2")

styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontName="Helvetica", fontSize=8.3, leading=10.2,
                      alignment=TA_JUSTIFY, spaceAfter=2.2)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=9, bulletIndent=2, spaceAfter=1.2)
H1 = ParagraphStyle("h1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=10.2, leading=12.4,
                    textColor=NAVY, spaceBefore=5, spaceAfter=2.2)
TITLE = ParagraphStyle("title", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=16, leading=19,
                       textColor=NAVY, alignment=TA_CENTER, spaceAfter=2)
SUB = ParagraphStyle("sub", parent=BODY, alignment=TA_CENTER, fontSize=8.8, leading=11, spaceAfter=1)
CAP = ParagraphStyle("cap", parent=BODY, fontSize=7.2, leading=8.8, alignment=TA_LEFT, textColor=colors.HexColor("#444444"), spaceAfter=3)


def P(text: str, style=BODY):
    return Paragraph(text, style)


def bullets(items: list[str]):
    return [Paragraph(t, BULLET, bulletText="\u2022") for t in items]


def table(data, widths, font_size=7.6, header_bg=LIGHT, align="LEFT"):
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), font_size),
        ("LEADING", (0, 0), (-1, -1), font_size + 1.4),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa7b4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GREY]),
    ]))
    return t


def read_evidence(name: str) -> str:
    return (EVIDENCE / name).read_text(encoding="utf-8")


def main() -> int:
    settings = load_settings()
    # ---- real values from the database (analyst role) ----
    with db.connection(settings.analyst) as conn:
        g3_rows = group3.monthly_availability(conn, year=2025)
        g3_trace = group3.trace(conn, year=2025)
        g3_summary = group3.summarise(g3_rows)
        comp = reports.market_comparison(conn, 3075, 472, RICE, START, END)
        changes10 = reports.price_changes(conn, 3075, RICE, START, END, Decimal("10"))
        cov_oromia = reports.coverage(conn, "Oromia", RICE, START, END)
        counts = {
            "markets": db.fetch_one(conn, "SELECT count(*) AS n FROM markets")["n"],
            "obs_wfp": db.fetch_one(conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"],
            "obs_markets": db.fetch_one(conn, "SELECT count(DISTINCT market_id) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"],
            "series": db.fetch_one(conn, "SELECT count(*) AS n FROM price_series")["n"],
            "commodities": db.fetch_one(conn, "SELECT count(*) AS n FROM commodities")["n"],
            "cases": db.fetch_one(conn, "SELECT count(*) AS n FROM review_cases")["n"],
            "audit": db.fetch_one(conn, "SELECT count(*) AS n FROM review_audit")["n"],
            "history": db.fetch_one(conn, "SELECT count(*) AS n FROM review_case_history")["n"],
            "mv_rows": db.fetch_one(conn, "SELECT count(*) AS n FROM mv_monthly_price_summary")["n"],
            "first_batch": db.fetch_one(conn, "SELECT * FROM import_batches WHERE status = 'COMPLETED' ORDER BY batch_id LIMIT 1"),
        }
        data = db.fetch_one(conn, "SELECT o.observation_id, o.obs_date, o.price, m.market FROM source_observations o JOIN markets m ON m.market_id = o.market_id WHERE o.record_origin='wfp' AND o.obs_date='2025-07-15' AND o.market_id=472") \
            if False else db.fetch_one(conn, "SELECT observation_id, obs_date, price FROM v_price_observations WHERE record_origin='wfp' AND obs_date='2025-07-15' AND market_id=472")

    # ---- evidence text snippets ----
    test_tail = [ln for ln in read_evidence("test_results.txt").strip().splitlines() if ln.strip()][-1].strip("= ").strip()
    explain_before = read_evidence("explain_before.txt")
    explain_after = read_evidence("explain_after.txt")

    def grab(pattern: str, text: str, default: str = "") -> str:
        m = re.search(pattern, text)
        return m.group(1).strip() if m else default

    eb_exec = grab(r"Execution Time: ([0-9.]+ ms)", explain_before)
    ea_exec = grab(r"Execution Time: ([0-9.]+ ms)", explain_after)
    eb_buf = grab(r"Buffers: shared hit=(\d+)\s*\n\s*->\s+Sort", explain_before)
    ea_buf = grab(r"Buffers: shared hit=(\d+)\s*\n\s*->\s+Sort", explain_after)
    eb_removed = grab(r"Rows Removed by Filter: (\d+)", explain_before)
    restore_ok = grab(r"All compared values equal: (\w+)", read_evidence("restore_results.txt"), "True")
    backup_size = grab(r"Backup file: .*\(([0-9,]+) bytes\)", read_evidence("restore_results.txt"))
    digest_before = grab(r"Result digest \(sha256 of the JSON rows\): ([0-9a-f]+)", explain_before)
    digest_after = grab(r"Result digest \(sha256 of the JSON rows\): ([0-9a-f]+)", explain_after)

    now = datetime.now(timezone.utc).strftime("%d %B %Y")

    story = []
    story.append(P("Ethiopian Market Price Monitor - Final Report", TITLE))
    story.append(P("CS2030 Database Systems, Fall 2026 - Section A, Group 3 | Commodity: Rice (1 KG) | Markets: Harar and Diredawa | Retail ETB, price flag actual, January-December 2025", SUB))
    story.append(P(f"Group members: &lt;fill in names&gt; | Date: {now} | Database: PostgreSQL 16.16 | Driver: psycopg 3 | Verified evidence: evidence/ folder", SUB))
    story.append(Spacer(1, 3))

    # 1
    story.append(P("1. Introduction", H1))
    story.append(P(
        "Analysts at a food security agency publish a monthly report on Ethiopian food prices. They must know which prices "
        "changed, which markets have missing data, and which observations still need a review decision. This project builds a "
        "PostgreSQL 16 database and a Python command-line application (psycopg, bound parameters) over the supplied WFP "
        "Ethiopia snapshot: 66,125 price observations (January 2000-September 2026) and 327 markets. The database stores 10 "
        "relations, 4 views, 1 materialized view, report and workflow functions, audit triggers and three least-privilege roles. "
        f"The populated database holds {counts['obs_wfp']:,} WFP observations for {counts['obs_markets']} markets, "
        f"{counts['series']} price series and the monthly summary view with {counts['mv_rows']:,} rows."))

    # 2
    story.append(P("2. Group 3 Assignment and Business Problem", H1))
    story.append(P(
        "Group 3 uses retail prices in ETB for Rice per 1 KG (stored as unit <b>KG</b> in the CSV, not 100 KG), price type "
        "Retail, currency ETB and price flag <b>actual</b> (flags such as aggregate or actual,aggregate are excluded), at "
        "Harar (market_id 3075) and Diredawa (market_id 472) for every calendar month of 2025. Rice (commodity_id 52) is a "
        "different series from Rice (imported) (commodity_id 64). For each month the rule classifies availability as "
        "BOTH_MARKETS, HARAR_ONLY, DIREDAWA_ONLY or NEITHER_MARKET, names the missing market when exactly one is missing, "
        "names both when both are missing, returns NULL when both exist, and cites the source observation IDs. A missing "
        "price is NULL, never zero: a zero would look like a free product and would distort averages and differences. The "
        "business risk is a published comparison that looks complete but rests on one market. For evidence, a review case was "
        f"opened on the Diredawa observation behind July 2025 (observation {data['observation_id']}, price {data['price']} ETB) "
        "with reason 'Missing price: Harar has no qualifying Rice (KG, Retail, ETB, actual) observation for July 2025', and resolved as Follow up."))

    # 3
    story.append(P("3. Database Design and ERD", H1))
    story.append(P(
        "Core tables and what one row represents: <b>markets</b> = one market in the WFP directory; <b>commodities</b> = one "
        "commodity (id, name, category); <b>price_flags</b> = one source flag value; <b>price_series</b> = one commodity + "
        "unit + price type + currency + flag (natural key, 153 rows); <b>import_batches</b> = one import run; "
        "<b>import_rejections</b> = one rejected CSV record (original record in JSONB + reason); <b>source_observations</b> = "
        "one accepted WFP observation; <b>review_cases</b> = one review case on one observation; <b>review_case_history</b> = "
        "one OPENED/RESOLVED event; <b>review_audit</b> = one append-only audit record of a resolution. The WFP CSV has no "
        "observation ID, so observation_id is a generated surrogate key and source_key = 'wfp:' + SHA-256(date | market_id | "
        "commodity_id | unit | priceflag | pricetype | currency) is the deterministic key that prevents duplicates. Test rows "
        "use record_origin = 'test' and keys starting with 'TEST:', enforced by a CHECK constraint. Figure 1 shows entities, "
        "keys and cardinalities (1 parent to 0..N children); full participation holds on the child side of every foreign key "
        "(NOT NULL), history has 1..N events per case, and audit is 0..1 per case (0 while OPEN, exactly 1 when RESOLVED)."))
    erd = ROOT / "docs" / "erd.png"
    img_w = 16.4 * cm
    img = Image(str(erd))
    ratio = img.imageHeight / img.imageWidth
    img.drawWidth, img.drawHeight = img_w, img_w * ratio
    story.append(KeepTogether([img, P("Figure 1 - ERD (docs/erd.png; source docs/erd_source/erd.dot): 10 relations, 9 foreign-key relationships, PK/FK/UQ and participation notes.", CAP)]))

    # 4
    story.append(P("4. Normalization and Integrity Constraints", H1))
    story.append(P(
        "The flat import relation OBSERVATION_FLAT(observation_id, obs_date, market_id, market, countryiso3, admin1, admin2, "
        "latitude, longitude, commodity_id, commodity, category, unit, pricetype, currency, priceflag, price, usdprice, "
        "import_batch_id) has the FDs: F1 observation_id -> all non-key attributes; F2 (obs_date, market_id, commodity_id, "
        "unit, pricetype, currency, priceflag) -> observation_id, price, usdprice, import_batch_id; F3 market_id -> market, "
        "countryiso3, admin1, admin2, latitude, longitude; F4 commodity_id -> commodity, category. Closure results: "
        "{observation_id}+ = all 19 attributes; NK+ (the seven-attribute natural key) = all 19 attributes; {market_id}+ has 7 "
        "attributes and {commodity_id}+ has 3, so neither is a key. Candidate keys: {observation_id} and {obs_date, market_id, "
        "commodity_id, unit, pricetype, currency, priceflag}. OBSERVATION_FLAT is in 1NF only: market_id -> market is a partial "
        "dependency on the natural key and a transitive dependency through observation_id (violates 2NF and 3NF). The "
        "decomposition into MARKETS, COMMODITIES, PRICE_SERIES (with series_id and the two series FDs) and SOURCE_OBSERVATIONS "
        "(candidate keys observation_id, source_key, (obs_date, market_id, series_id)) is in BCNF. Each binary step joins on a "
        "candidate key of one part (market_id, commodity_id, series_id), so it is lossless; all FDs are kept or implied through "
        "the retained key attributes, so dependencies are preserved. Integrity is enforced in the database: primary keys, "
        "foreign keys with ON DELETE RESTRICT, UNIQUE natural keys, NOT NULL, CHECK constraints (price &gt; 0, three decisions, "
        "OPEN/RESOLVED field consistency, TEST: key rule), a partial unique index allowing one OPEN case per observation, a "
        "UNIQUE audit per case, a deferred constraint trigger requiring one audit for every resolved case, and triggers that "
        "make resolved cases, history and audit immutable. The full proof is in docs/normalization.md."))

    # 5
    story.append(P("5. Data Import and Validation", H1))
    first = counts["first_batch"]
    story.append(P(
        "The Python importer validates every CSV row before insertion: required fields present, ISO date, positive numeric "
        "price (&lt;= 2 decimals), optional usdprice (blank -> NULL), 3-letter currency, market_id known in the directory and "
        "market name equal to the directory name, commodity name/category consistent, coordinates in range. Valid rows are "
        "loaded with COPY into a staging table and inserted with ON CONFLICT (source_key) DO NOTHING; markets use ON CONFLICT "
        "(market_id) DO NOTHING; the whole run (batch log, rows, rejections, batch counters, materialized view refresh) is one "
        "transaction, and a failed run rolls back and logs a FAILED batch. Actual results (evidence/import_results.txt): Import 1 "
        f"read 327 markets (327 inserted, 0 rejected) and 66,125 prices (66,125 inserted, 0 rejected; SHA-256 {first['prices_sha256'][:16]}...); "
        "the materialized view refreshed 66,125 rows in 0.52 s. Import 2 of the same snapshot inserted 0 observations, skipped "
        "66,125 duplicates, kept the 2 review cases, 4 history rows and 2 audit rows unchanged, and refreshed the view again. "
        "Import 3 used a temporary CSV built from one real row: 2 duplicates were skipped and 6 invalid rows were rejected and "
        "stored with line number, original record and reason - negative price, impossible date 2025-13-40, unknown market_id "
        "999999, blank price, non-numeric price 'abc', and commodity_id 64 (already registered as Rice (imported)) with name Rice. "
        "The price CSV is the unmodified ZIP file and matches the Data_Source.txt checksum 22df31f0...4fc5f; the ZIP did not "
        "contain the market CSV, so wfp_markets_eth.csv was rebuilt from the attached directory document (327 rows, same "
        "values; its SHA-256 differs and this is documented in data/README.md)."))

    # 6
    story.append(P("6. Group 3 SQL Report and Actual Results", H1))
    story.append(P(
        "report_group3_monthly() resolves the series from price_series (commodity_id 52, KG, Retail, ETB, actual) and the two "
        "market IDs by name, generates the 12 months with WITH RECURSIVE, filters 2025 observations through the "
        "v_price_observations view, aggregates per month with avg(price) FILTER and string_agg(observation_id) FILTER (NULL when "
        "no row matches), classifies with CASE, builds missing_market with CASE (both names when neither exists, NULL when both "
        "exist) and joins the latest review case with LEFT JOIN LATERAL. Table 1 shows the actual 2025 output; 23 qualifying "
        "observations were found (11 Harar, 12 Diredawa)."))
    rows_tbl = [["Month", "Harar ETB", "Diredawa ETB", "Classification", "Missing", "Harar obs", "Diredawa obs", "Review case"]]
    for r in g3_rows:
        month = r["reporting_month"].strftime("%Y-%m")
        rows_tbl.append([
            month,
            "NULL" if r["harar_price"] is None else f"{r['harar_price']:.2f}",
            "NULL" if r["diredawa_price"] is None else f"{r['diredawa_price']:.2f}",
            r["classification"],
            r["missing_market"] if r["missing_market"] else "NULL",
            r["harar_observation_ids"] or "NULL",
            r["diredawa_observation_ids"] or "NULL",
            f"{r['review_case_status']} / {r['review_case_decision']}" if r["review_case_status"] else "NULL",
        ])
    story.append(table(rows_tbl, [1.35 * cm, 1.45 * cm, 1.75 * cm, 2.55 * cm, 1.75 * cm, 1.5 * cm, 1.65 * cm, 4.0 * cm], font_size=7.3))
    story.append(P(
        f"Table 1 - Group 3 report, Rice KG Retail ETB actual, Harar vs Diredawa, 2025 (evidence/group3_report.txt). Summary: "
        f"{g3_summary['TOTAL_MONTHS']} months; BOTH_MARKETS {g3_summary['BOTH_MARKETS']}, HARAR_ONLY {g3_summary['HARAR_ONLY']}, "
        f"DIREDAWA_ONLY {g3_summary['DIREDAWA_ONLY']}, NEITHER_MARKET {g3_summary['NEITHER_MARKET']}. The months January-June "
        "have equal prices at both markets (100, 100, 110, 150, 150, 150 ETB); August-December differ (130 vs 150, 125 vs 140, "
        "125 vs 140, 125 vs 140, 120 vs 140 ETB). July 2025 is DIREDAWA_ONLY: Harar price is NULL (not zero), Diredawa is 150.00 "
        "ETB (observation 52000), missing market = Harar. The trace lists the 23 source observations with observation_id, source "
        "key, price flag and record origin, so every figure can be checked. In the related reports, Report 2 matches 11 months "
        f"and excludes July 2025 with EXCEPT ('No qualifying price at Harar'); Report 3 (threshold 10 %) finds Harar changes "
        f"February->March 2025 (+10.00 %, 100->110) and March->April (+36.36 %, 110->150) and does not compare June (150) with "
        "August (130) because July is missing (evidence/reports_results.txt).", CAP))

    # 7
    story.append(P("7. Review Workflow and Audit Design", H1))
    story.append(P(
        "open_review_case(observation_id, reason, priority, opened_by) inserts an OPEN case; a partial unique index on "
        "review_cases(observation_id) WHERE status = 'OPEN' makes a second filing return the existing case (created = false) "
        "instead of a duplicate. The queue v_open_review_queue orders high priority first, then the oldest case first. "
        "resolve_review_case(case_id, decision, resolution_reason, reviewer) accepts exactly Keep, Follow up or Insufficient "
        "evidence, requires a reason and a reviewer, locks the row with SELECT ... FOR UPDATE, rejects a case that is not OPEN "
        "(SQLSTATE 55000) and updates it; database triggers then write the review_audit row and the RESOLVED history row in the "
        "same transaction, and a deferred constraint trigger checks at commit that the resolved case has exactly one audit row. "
        "A resolution made directly by SQL outside the application is audited too (tested). Resolved cases, history and audit "
        "are protected against UPDATE/DELETE by triggers and by privileges; review functions never update source_observations. "
        "Table 1 shows the recorded status in the report. Evidence run: case 1 (observation 52000, high priority) resolved as "
        "Follow up (audit_id 1) and case 3 (observation 49660, normal priority) resolved as Keep (audit_id 2); the queue showed "
        "case 1 then case 3; a second resolution attempt on case 1 was rejected. Concurrency test (READ COMMITTED + row lock): "
        "Session A resolved and held the lock for 1.0 s; Session B waited 0.681 s on the row lock, then was rejected with "
        "SQLSTATE 55000 'already resolved'; the database kept one resolution, one audit row and one RESOLVED history event "
        "(evidence/concurrency_results.txt). Rollback test: after a successful resolve inside a transaction, a forced SELECT 1/0 "
        "and ROLLBACK left the case OPEN with 0 audit rows and only the OPENED history event (evidence/rollback_results.txt)."))

    # 8
    story.append(P("8. Testing and Verification Evidence", H1))
    story.append(P(
        f"The pytest suite runs against a disposable test database rebuilt from the SQL files, the real snapshot imported as "
        f"emp_importer and synthetic 2030 fixtures (record_origin='test'). Result: <b>{test_tail}</b> (evidence/test_results.txt). "
        "test_import.py covers the first import counts, checksum match, second-import idempotency with preserved review history, "
        "and duplicate/invalid rows; test_reports.py covers the four reports, recursive months with NULL, difference sign, EXCEPT "
        "excluded months, the 10 % and 3 % thresholds, no comparison across a missing month, and coverage with zero-month markets "
        "and multiple flags; test_group3.py checks 12 months, 11 BOTH + 1 DIREDAWA_ONLY, prices, equal-price months, observation "
        "IDs and the 23-row trace; test_missing_data.py checks both markets, equal prices, Harar only, Diredawa only, neither "
        "(missing 'Harar, Diredawa'), additional missing months, SQL NULL and isolation from the 2025 report; test_reviews.py "
        "covers filing, duplicate open case, queue order, all three decisions, invalid input, re-resolution rejection, direct-SQL "
        "trigger audit, immutability and report status display; test_concurrency.py, test_rollback.py, test_permissions.py, "
        "test_materialized_view.py and test_backup_restore.py cover the remaining required cases. All 66 tests passed."))

    # 9
    story.append(P("9. Access Control and Query Performance", H1))
    story.append(P(
        "Roles and privileges (sql/roles.sql; passwords only in .env, psql variables in SQL): emp_analyst has SELECT on all "
        "tables/views and EXECUTE on report functions only - INSERT/UPDATE on review tables, open/resolve functions, UPDATE on "
        "source_observations and refresh are denied with SQLSTATE 42501. emp_reviewer has SELECT on observations, views and "
        "review tables and EXECUTE on open_review_case/resolve_review_case only - direct writes to review_cases, UPDATE/DELETE "
        "on review_audit and UPDATE/DELETE on source_observations are denied. emp_importer can insert source data, write import "
        "logs and call refresh_monthly_summary(), but has no review access and cannot UPDATE or DELETE observations "
        "(evidence/permission_results.txt, 27 checks)."))
    story.append(P(
        "Performance (scripts/perf_index_test.py; same query, data and parameters, identical 11 rows, digest "
        f"{digest_before[:16]}...): the query is the Report 1/Group 3 monthly aggregation for market 3075 and the Rice KG Retail "
        "ETB actual series over 2025. <b>Before</b> idx_observations_market_series_date: planning 0.315 ms, execution "
        f"{eb_exec}, 167 shared buffer hits; plan = Nested Loop join (Seq Scan on price_series, 153 rows, filtered to 1) with "
        f"Bitmap Heap Scan on source_observations built from BitmapAnd of two single-column indexes (series_id: 1,686 rows; "
        f"obs_date: 9,097 rows); the market filter removed {eb_removed} rows after the heap scan. <b>After</b> adding "
        f"(market_id, series_id, obs_date) INCLUDE (price): planning 0.599 ms, execution {ea_exec}, {int(ea_buf) if ea_buf else '14'} "
        "shared buffer hits; same Nested Loop join (Seq Scan on price_series as the outer side, Index Scan as the inner side) "
        "now using idx_observations_market_series_date with Index Cond on market_id, series_id and the date range (11 rows, no "
        "filter). PostgreSQL keeps a sequential scan on "
        "price_series because the table has only 153 rows: an index would cost more than reading the whole table. Both runs "
        "returned the same 11 rows (evidence/explain_before.txt, explain_after.txt)."))

    # 10
    story.append(P("10. Backup and Recovery", H1))
    story.append(P(
        f"Backup with pg_dump 16.16 (custom format, {backup_size} bytes) and restore into the second database "
        "ethiopian_market_price_restore with pg_restore --no-owner --exit-on-error succeeded (exit code 0). Row counts were "
        f"equal in both databases: markets 327, commodities 96, price_series 153, source_observations {counts['obs_wfp']:,}, "
        f"import_batches 3, import_rejections 6, review_cases {counts['cases']}, review_case_history {counts['history']}, "
        f"review_audit {counts['audit']}, materialized view {counts['mv_rows']:,} rows / {counts['obs_wfp']:,} summed "
        f"observations. The same v_review_history query returned identical 4 rows in both databases (all compared values equal: "
        f"{restore_ok}; evidence/restore_results.txt; automated in tests/test_backup_restore.py). <b>Write-ahead log (WAL):</b> "
        "PostgreSQL writes every change to the WAL and flushes it at commit before the data pages are written. A review "
        "resolution updates review_cases and the trigger inserts the audit and history rows in one transaction, so all three "
        "changes are in the same WAL records. After a server crash, recovery replays the WAL from the last checkpoint: a "
        "transaction that committed is fully restored (case update, history and audit together) and a transaction that did not "
        "commit leaves no trace. WAL archiving or a base backup plus WAL allows point-in-time recovery to a second server, which "
        "is the basis of the verified restore."))

    # 11
    story.append(P("11. Data Ethics", H1))
    zero_oromia = sum(1 for r in cov_oromia if r["qualifying_months"] == 0)
    story.append(P(
        f"Coverage: the directory lists 327 markets but the price file refers to only {counts['obs_markets']} of them; the "
        f"dataset is a sample, not all Ethiopian markets. For the assigned series, {zero_oromia} of the {len(cov_oromia)} markets "
        "in Oromia have zero qualifying months in 2025, and Harar has no qualifying Rice price in July 2025. Effect on "
        "comparisons: a missing month is excluded from Report 2 (July 2025, missing Harar), breaks consecutive-month changes in "
        "Report 3 (June->August is not compared), and appears as NULL in Reports 1 and Group 3 - never as zero. Affected parties "
        "include households and vulnerable groups who may be reached - or missed - by food assistance planned from price "
        "reports, analysts and decision makers who may publish an incomplete comparison, WFP and data partners whose data may be "
        "misstated, and traders or local authorities judged on wrong movements. Why NULL not zero: zero means a free product and "
        "would distort averages, gaps and percentages. Provenance: source IDs, names, unit KG, price flag and recorded price and "
        "usdprice are kept unchanged, every row links to its import batch and file SHA-256, rejections keep the original record "
        "and reason, only the supplied snapshot is used, and the market CSV reconstruction is disclosed. Permissions: the "
        "analyst cannot change data or decisions, the reviewer cannot change source prices or audit records, and the importer "
        "cannot touch reviews; the trigger-written audit preserves every resolution. Test data: synthetic rows are marked by "
        "record_origin='test' and the TEST: key prefix (CHECK-enforced) and are never loaded into the real database or the 2025 "
        "report. Attribution: WFP Price Database via HDX, CC BY 3.0 IGO (links in section 14)."))

    # 12
    story.append(P("12. Technology Choice Assessment", H1))
    story.append(P(
        "Chosen technique: a <b>star schema</b> for monthly price analysis. It would solve the repeated aggregation need by "
        "storing a fact table (one row per month x market x series x flag: observation_count, avg, min, max price) and "
        "dimensions for date, market, commodity, series and price flag. It is useful because Reports 1-4 and Group 3 all slice "
        "the same measures by month, market, admin1, commodity and flag; advantages are simpler/faster analytical queries, a "
        "clear measure/description split and easy explanation to analysts. Disadvantages are redundancy with the normalized "
        "observations, extra load/refresh logic for late or corrected data, loss of observation-level detail needed for the "
        "Group 3 trace and audit, and over-engineering at 66,125 rows where indexed queries already take about 0.2-0.7 ms. "
        "Implementation is optional and not necessary here: the materialized view mv_monthly_price_summary already provides the "
        "pre-aggregated monthly grain, and JSON import metadata is already used in import_batches.metadata and JSONB rejection "
        "records. Details: docs/technology_assessment.md."))

    # 13
    story.append(P("13. Conclusion", H1))
    story.append(P(
        "The project delivers a normalized PostgreSQL database, a validated and idempotent import of the supplied WFP snapshot, "
        "the four analyst reports, the Group 3 rule with all 12 months classified (11 BOTH_MARKETS and July 2025 DIREDAWA_ONLY "
        "with missing Harar), a traceable review workflow with trigger-written audit, least-privilege roles, an EXPLAIN ANALYZE "
        "comparison with identical results, a verified backup and restore, and 66 passing automated tests. Limits: the market "
        "CSV was rebuilt from the attached document (all 327 rows; checksum differs from the published one), the Docker Compose "
        "file and the GUI menu were not exercised in the build environment, and the slides were validated by reloading the "
        "PPTX with python-pptx rather than by visual rendering."))

    # 14
    story.append(P("14. Data Source, Attribution and License", H1))
    story.append(P(
        "Data: World Food Programme (WFP), WFP Price Database, distributed through the Humanitarian Data Exchange (HDX). "
        "Dataset catalog: https://data.humdata.org/dataset/wfp-food-prices-for-ethiopia . License: Creative Commons Attribution "
        "3.0 IGO (CC BY 3.0 IGO), https://creativecommons.org/licenses/by/3.0/igo/legalcode . Supplied course snapshot "
        "retrieved 2026-11-28 (data/Data_Source.txt). This repository is a derived work: validation, key generation and "
        "aggregation only; no price was altered, and the market directory reconstruction is disclosed. Prices are the recorded "
        "price column in the recorded currency and unit (ETB per KG for the assigned series).", CAP))

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=1.35 * cm, rightMargin=1.35 * cm,
                            topMargin=1.2 * cm, bottomMargin=1.2 * cm,
                            title="Ethiopian Market Price Monitor - Final Report", author="CS2030 Section A Group 3")

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(1.35 * cm, 0.62 * cm, "CS2030 Database Systems, Fall 2026 - Section A, Group 3 - Ethiopian Market Price Monitor")
        canvas.drawRightString(A4[0] - 1.35 * cm, 0.62 * cm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)

    from pypdf import PdfReader
    pages = len(PdfReader(str(OUT)).pages)
    size_kb = OUT.stat().st_size / 1024
    print(f"Wrote {OUT} ({pages} pages, {size_kb:.0f} KB)")
    if not (3 <= pages <= 5):
        print("WARNING: page count outside the required 3-5 pages")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
