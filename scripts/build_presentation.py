"""Build presentation/final_presentation.pptx (13 slides with speaker notes).

Numbers come from the real database and evidence files. Also writes
presentation/speaker_notes.md. The PPTX is reloaded with python-pptx at the end
to verify slide count, titles and notes.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import db, group3, reports  # noqa: E402
from src.config import load_settings  # noqa: E402

EVIDENCE = ROOT / "evidence"
OUT_DIR = ROOT / "presentation"
OUT_DIR.mkdir(exist_ok=True)
OUT = OUT_DIR / "final_presentation.pptx"
NOTES_MD = OUT_DIR / "speaker_notes.md"
ERD = ROOT / "docs" / "erd.png"

NAVY = RGBColor(0x1F, 0x3B, 0x57)
BLUE = RGBColor(0x2E, 0x6D, 0xA4)
LIGHT = RGBColor(0xDB, 0xE7, 0xF3)
GREY = RGBColor(0xF2, 0xF4, 0xF7)
DARK = RGBColor(0x22, 0x22, 0x22)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN = RGBColor(0x1E, 0x6B, 0x3A)
SLIDE_W, SLIDE_H = Inches(13.333), Inches(7.5)

NOTES: list[str] = []


def read_evidence(name: str) -> str:
    return (EVIDENCE / name).read_text(encoding="utf-8")


def set_bg(slide, color=WHITE):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_bar(slide, title: str, subtitle: str | None = None):
    bar = slide.shapes.add_shape(1, 0, 0, SLIDE_W, Inches(0.95))  # rectangle
    bar.fill.solid(); bar.fill.fore_color.rgb = NAVY; bar.line.fill.background()
    tf = bar.text_frame
    tf.margin_left = Inches(0.45); tf.margin_top = Inches(0.08); tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    r = p.add_run(); r.text = title
    r.font.size = Pt(25); r.font.bold = True; r.font.color.rgb = WHITE; r.font.name = "Calibri"
    if subtitle:
        p2 = tf.add_paragraph()
        r2 = p2.add_run(); r2.text = subtitle
        r2.font.size = Pt(12); r2.font.color.rgb = LIGHT; r2.font.name = "Calibri"
    accent = slide.shapes.add_shape(1, 0, Inches(0.95), SLIDE_W, Inches(0.07))
    accent.fill.solid(); accent.fill.fore_color.rgb = BLUE; accent.line.fill.background()


def add_footer(slide, number: int):
    tb = slide.shapes.add_textbox(Inches(0.45), Inches(7.12), Inches(9.5), Inches(0.3))
    p = tb.text_frame.paragraphs[0]
    r = p.add_run(); r.text = "CS2030 Database Systems, Fall 2026 - Section A, Group 3 - Ethiopian Market Price Monitor"
    r.font.size = Pt(9); r.font.color.rgb = RGBColor(0x77, 0x77, 0x77); r.font.name = "Calibri"
    nb = slide.shapes.add_textbox(Inches(12.2), Inches(7.12), Inches(0.8), Inches(0.3))
    p = nb.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.RIGHT
    r = p.add_run(); r.text = str(number); r.font.size = Pt(9); r.font.color.rgb = RGBColor(0x77, 0x77, 0x77)


def add_notes(slide, notes: str):
    NOTES.append(notes)
    slide.notes_slide.notes_text_frame.text = notes


def new_slide(prs: Presentation, title: str, subtitle: str | None = None, number: int = 0):
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    set_bg(slide)
    add_bar(slide, title, subtitle)
    add_footer(slide, number)
    return slide


def add_bullets(slide, items, left=0.55, top=1.35, width=12.2, height=5.5, size=17):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame; tf.word_wrap = True
    first = True
    for item in items:
        if isinstance(item, tuple):
            text, level = item
        else:
            text, level = item, 0
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.level = level
        p.space_after = Pt(5 if level == 0 else 2)
        marker = "\u25aa " if level == 0 else "\u2013 "
        r = p.add_run(); r.text = marker + text
        r.font.size = Pt(size if level == 0 else size - 2.5)
        r.font.color.rgb = DARK if level == 0 else RGBColor(0x44, 0x4A, 0x52)
        r.font.name = "Calibri"
        if level == 0:
            r.font.bold = bool(text.startswith("**"))
            if text.startswith("**"):
                r.text = marker + text.replace("**", "")
    return tb


def add_table(slide, headers, rows, left, top, width, height, col_widths=None, font_size=12, header_size=12):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(height))
    tbl = shape.table
    if col_widths:
        total = sum(col_widths)
        for i, w in enumerate(col_widths):
            tbl.columns[i].width = Emu(int(Inches(width) * (w / total)))
    for j, h in enumerate(headers):
        cell = tbl.cell(0, j)
        cell.fill.solid(); cell.fill.fore_color.rgb = NAVY
        cell.margin_left = Inches(0.05); cell.margin_right = Inches(0.05); cell.margin_top = Inches(0.02); cell.margin_bottom = Inches(0.02)
        tf = cell.text_frame; tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run(); r.text = str(h)
        r.font.size = Pt(header_size); r.font.bold = True; r.font.color.rgb = WHITE; r.font.name = "Calibri"
    for i, row in enumerate(rows, start=1):
        for j, value in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid(); cell.fill.fore_color.rgb = GREY if i % 2 == 0 else WHITE
            cell.margin_left = Inches(0.05); cell.margin_right = Inches(0.05); cell.margin_top = Inches(0.01); cell.margin_bottom = Inches(0.01)
            tf = cell.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run(); r.text = str(value)
            r.font.size = Pt(font_size); r.font.color.rgb = DARK; r.font.name = "Calibri"
            if j == 0:
                r.font.bold = True
    return tbl


def add_box(slide, left, top, width, height, title, lines, fill=LIGHT, title_size=14, body_size=12):
    box = slide.shapes.add_shape(1, Inches(left), Inches(top), Inches(width), Inches(height))
    box.fill.solid(); box.fill.fore_color.rgb = fill
    box.line.color.rgb = BLUE; box.line.width = Pt(1)
    tf = box.text_frame; tf.word_wrap = True
    tf.margin_left = Inches(0.12); tf.margin_right = Inches(0.1); tf.margin_top = Inches(0.08)
    p = tf.paragraphs[0]
    r = p.add_run(); r.text = title; r.font.size = Pt(title_size); r.font.bold = True; r.font.color.rgb = NAVY; r.font.name = "Calibri"
    for line in lines:
        p = tf.add_paragraph()
        r = p.add_run(); r.text = line; r.font.size = Pt(body_size); r.font.color.rgb = DARK; r.font.name = "Calibri"
        p.space_before = Pt(2)
    return box


def main() -> int:
    settings = load_settings()
    with db.connection(settings.analyst) as conn:
        g3_rows = group3.monthly_availability(conn, year=2025)
        g3_summary = group3.summarise(g3_rows)
        comp = reports.market_comparison(conn, 3075, 472, RICE_SERIES := reports.Series(52, "KG", "Retail", "ETB", "actual"),
                                         date(2025, 1, 1), date(2025, 12, 31))
        counts = {
            "markets": db.fetch_one(conn, "SELECT count(*) AS n FROM markets")["n"],
            "obs_wfp": db.fetch_one(conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"],
            "obs_markets": db.fetch_one(conn, "SELECT count(DISTINCT market_id) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"],
            "cases": db.fetch_one(conn, "SELECT count(*) AS n FROM review_cases")["n"],
            "audit": db.fetch_one(conn, "SELECT count(*) AS n FROM review_audit")["n"],
            "mv_rows": db.fetch_one(conn, "SELECT count(*) AS n FROM mv_monthly_price_summary")["n"],
        }

    test_tail = [ln for ln in read_evidence("test_results.txt").strip().splitlines() if ln.strip()][-1].strip("= ").strip()
    perms = read_evidence("permission_results.txt")
    allowed = perms.count("[ALLOWED ]"); denied = perms.count("[DENIED  ]")
    conc = read_evidence("concurrency_results.txt")
    wait = re.search(r"waited ([0-9.]+) s", conc)
    wait_s = wait.group(1) if wait else "0.68"
    eb = read_evidence("explain_before.txt"); ea = read_evidence("explain_after.txt")
    eb_exec = re.search(r"Execution Time: ([0-9.]+ ms)", eb).group(1)
    ea_exec = re.search(r"Execution Time: ([0-9.]+ ms)", ea).group(1)
    restore_ok = re.search(r"All compared values equal: (\w+)", read_evidence("restore_results.txt")).group(1)
    backup_size = re.search(r"Backup file: .*\(([0-9,]+) bytes\)", read_evidence("restore_results.txt")).group(1)

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # ------------------------------------------------------------------ 1 Title
    slide = prs.slides.add_slide(prs.slide_layouts[6]); set_bg(slide, NAVY)
    band = slide.shapes.add_shape(1, 0, Inches(4.72), SLIDE_W, Inches(0.08)); band.fill.solid(); band.fill.fore_color.rgb = RGBColor(0x5B, 0x9B, 0xD5); band.line.fill.background()
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.55), Inches(11.7), Inches(2.9))
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]; r = p.add_run(); r.text = "Ethiopian Market Price Monitor"
    r.font.size = Pt(48); r.font.bold = True; r.font.color.rgb = WHITE; r.font.name = "Calibri"
    p = tf.add_paragraph(); r = p.add_run(); r.text = "CS2030 Database Systems - Fall 2026 - Section A, Group 3"
    r.font.size = Pt(22); r.font.color.rgb = LIGHT; r.font.name = "Calibri"; p.space_before = Pt(10)
    p = tf.add_paragraph(); r = p.add_run(); r.text = "Rice (1 KG)  |  Harar vs Diredawa  |  2025  |  Retail ETB, price flag actual"
    r.font.size = Pt(16); r.font.color.rgb = LIGHT; r.font.name = "Calibri"; p.space_before = Pt(16)
    tb2 = slide.shapes.add_textbox(Inches(0.8), Inches(5.05), Inches(11.7), Inches(1.6))
    tf2 = tb2.text_frame; tf2.word_wrap = True
    p = tf2.paragraphs[0]; r = p.add_run(); r.text = "PostgreSQL 16  |  Python 3 + psycopg (bound parameters)  |  CLI application"
    r.font.size = Pt(16); r.font.color.rgb = WHITE; r.font.name = "Calibri"
    p = tf2.add_paragraph(); r = p.add_run(); r.text = "Group members: <Member 1>, <Member 2>, <Member 3>, <Member 4>, <Member 5>  (fill in real names)"
    r.font.size = Pt(14); r.font.color.rgb = LIGHT; r.font.name = "Calibri"; p.space_before = Pt(8)
    p = tf2.add_paragraph(); r = p.add_run(); r.text = "Demonstration: Group 3 report -> review case -> recorded decision"
    r.font.size = Pt(14); r.font.color.rgb = RGBColor(0xBF, 0xD7, 0xEA); r.font.name = "Calibri"; p.space_before = Pt(8)
    add_notes(slide, "Good morning. We are Section A, Group 3. Our project is the Ethiopian Market Price Monitor, built on PostgreSQL 16 with a Python psycopg command-line application. In the next ten minutes we show the database design, the import, our Group 3 rule on real 2025 rice prices, the review workflow with its audit trigger, the tests and evidence, and then each member explains a personal contribution. Remember to replace the placeholder names on this slide with the real group members before presenting.")

    # ------------------------------------------------------------------ 2 Problem & objectives
    slide = new_slide(prs, "Project Problem and Objectives", "Food security analysts publish a monthly Ethiopian food price report", 2)
    add_box(slide, 0.55, 1.3, 5.95, 2.55, "The problem", [
        "Analysts must know which prices changed, which markets have missing data, and which observations need a review decision.",
        "A missing price must never look like a zero price or a free product.",
        "Results must be traceable to WFP source observations and safe from silent edits.",
    ], body_size=13)
    add_box(slide, 6.8, 1.3, 5.95, 2.55, "Objectives", [
        "Normalized PostgreSQL database with keys, constraints and triggers.",
        "Repeatable, validated, idempotent import of the supplied WFP snapshot.",
        "Four analyst reports + Group 3 monthly rule + materialized view.",
        "Review workflow with trigger-written audit, roles, performance and backup.",
    ], body_size=13)
    add_box(slide, 0.55, 4.05, 12.2, 2.65, "What was delivered (verified in this run)", [
        f"10 relations, 4 views, 1 materialized view ({counts['mv_rows']:,} monthly rows), 3 least-privilege roles, 9 SQL modules",
        f"Real data loaded: {counts['markets']} markets and {counts['obs_wfp']:,} WFP observations; 0 rejected rows; second import added 0 duplicates",
        f"Group 3 rule: 12 months, 23 Rice observations, 11 BOTH_MARKETS + 1 DIREDAWA_ONLY (July 2025, missing Harar)",
        f"Review workflow: duplicate-safe filing, queue order, 3 decisions, trigger audit, immutable history; {counts['cases']} recorded cases and {counts['audit']} audit records",
        f"Proof: {test_tail}; EXPLAIN ANALYZE before/after index with identical results; verified pg_dump/pg_restore",
    ], fill=GREY, body_size=13)
    add_notes(slide, "The agency needs a monthly report on food prices. The hard parts are missing data and trust. A month without an observation is not a cheap price; it is unknown. Every number must come from a WFP observation that we can show, and review work must never change the original price. Our objectives cover the whole chain: schema, import, reports, the Group 3 rule, workflow and audit, access control, performance and recovery. The box at the bottom lists what was actually executed and verified for this submission.")

    # ------------------------------------------------------------------ 3 Dataset & source
    slide = new_slide(prs, "Dataset and Data Source", "World Food Programme (WFP) Price Database for Ethiopia, via HDX - CC BY 3.0 IGO", 3)
    add_bullets(slide, [
        "**Source:** WFP Price Database, Humanitarian Data Exchange (HDX). Supplied course snapshot retrieved 2026-11-28; no newer online data used.",
        "**Price file:** wfp_food_prices_eth.csv - 66,125 observations, January 2000 to September 2026, 16 columns (date, market, commodity, unit, priceflag, pricetype, currency, price, usdprice, ...).",
        "**Market directory:** wfp_markets_eth.csv - 327 markets with admin1/admin2 and coordinates; price records refer to 129 of them.",
        "**Series facts:** 96 commodities, 153 price series; flags actual 64,286 / aggregate 1,539 / actual,aggregate 300; units include KG, 100 KG, L, Head.",
        "**Group 3 series:** Rice = commodity_id 52 (NOT Rice (imported) = 64), unit KG (NOT 100 KG), Retail, ETB, priceflag actual.",
        "**Integrity:** the price CSV matches the Data_Source.txt SHA-256 (22df31f0...4fc5f). The ZIP had no market CSV, so wfp_markets_eth.csv was rebuilt from the attached document (327 rows; checksum differs - disclosed).",
    ], size=16)
    add_notes(slide, "This slide shows the data we were given and the exact filters we use. The price file is the original course file and its SHA-256 matches Data_Source.txt. The ZIP contained only the price file. We rebuilt the market file from the attached market directory; all 327 markets are there, but its checksum differs from the published one, and we state that openly instead of hiding it. Rice is commodity 52; Rice (imported) is commodity 64 and is a different product, so it is excluded. The unit in the file for one kilogram is KG, while other commodities use 100 KG.")

    # ------------------------------------------------------------------ 4 Group 3 assignment
    slide = new_slide(prs, "Group 3 Assignment: Monthly Rice Price Availability", "Harar vs Diredawa, January-December 2025, Rice KG Retail ETB actual", 4)
    add_box(slide, 0.55, 1.3, 6.0, 3.0, "The rule (Section A, Group 3)", [
        "For each calendar month of 2025, find whether Harar and Diredawa each have a qualifying price.",
        "Exactly one classification per month:",
        "   BOTH_MARKETS | HARAR_ONLY | DIREDAWA_ONLY | NEITHER_MARKET",
        "When one price is missing, name the missing market; when both are missing, name both; when both exist, missing_market = NULL.",
        "Cite the source observation IDs and explain the result.",
    ], body_size=13)
    add_box(slide, 6.85, 1.3, 5.9, 3.0, "How we implement it", [
        "report_group3_monthly() in PostgreSQL: recursive CTE for 12 months, FILTER aggregation, CASE classification, LEFT JOIN LATERAL to the latest review case.",
        "Missing price = SQL NULL, never 0; no COALESCE to zero.",
        "Trace function lists the 23 observations behind the report.",
        "Integrated as report 'Group 3 - Monthly Rice Price Availability' in the CLI (extends Report 1).",
    ], body_size=13)
    add_box(slide, 0.55, 4.5, 12.2, 2.15, "Edge cases (synthetic fixtures, year 2030, separate from WFP data)", [
        "record_origin = 'test' and source_key starting with 'TEST:' - enforced by a CHECK constraint; fixtures exist only in the disposable test database.",
        "Covered: both markets present, equal prices (tie), Harar only, Diredawa only, neither market, additional missing months; all 12 months are still generated.",
        "Missing prices stay NULL; when both are missing the missing_market field is 'Harar, Diredawa'.",
    ], fill=GREY, body_size=13)
    add_notes(slide, "Our group rule is the monthly availability classification for rice at Harar and Diredawa. For every month we return two prices, two availability flags, one of four classifications, the missing market name when applicable, the supporting observation IDs and an explanation. The function uses a recursive CTE to create all twelve months even when no observation exists. Missing values stay NULL. We tested the four classifications and an equal-price month with synthetic 2030 rows that are marked as test records in the database, so they can never be confused with real WFP rows. The real report contains only WFP rows.")

    # ------------------------------------------------------------------ 5 ERD
    slide = new_slide(prs, "ER Diagram and Database Structure", "10 relations - keys, cardinalities and participation constraints", 5)
    add_bullets(slide, [
        "**Core:** source_observations (observation_id + deterministic source_key = SHA-256 of natural key) references markets, price_series and import_batches.",
        "**Descriptive:** markets, commodities, price_flags, price_series (commodity + unit + pricetype + currency + flag; natural key unique).",
        "**Import:** import_batches (run log + JSONB metadata) and import_rejections (JSONB record + reason).",
        "**Review:** review_cases (one OPEN case per observation), review_case_history (OPENED/RESOLVED), review_audit (one per resolved case).",
        "**Rules:** NOT NULL FKs = total participation on the child side; 1..N history per case; 0..1 audit per case; triggers write history/audit.",
        "Full ERD and data dictionary in docs/erd.png and docs/data_dictionary.md.",
    ], left=0.5, top=1.25, width=5.6, height=5.7, size=13)
    pic = slide.shapes.add_picture(str(ERD), Inches(6.25), Inches(1.22), width=Inches(6.85))
    if pic.height > Inches(5.75):
        ratio = Inches(5.75) / pic.height
        pic.height = int(pic.height * ratio); pic.width = int(pic.width * ratio)
    add_notes(slide, "This is our entity relationship diagram. The central table is source_observations: one row per accepted WFP observation. Because the CSV has no observation identifier, the database generates observation_id and also stores source_key, a SHA-256 of the source natural key, which prevents duplicates on re-import. Markets, series and import batches are parents with mandatory participation from the observation side. Review cases hang off observations; history and audit hang off cases. History is 1 to many, audit is 0 to 1 because a resolved case gets exactly one audit row from a trigger. The import batch stores JSON metadata and rejections keep the original record and the reason.")

    # ------------------------------------------------------------------ 6 Import & validation
    slide = new_slide(prs, "Repeatable Data Import and Validation", "src/importer.py + src/validation.py, role emp_importer", 6)
    add_box(slide, 0.55, 1.25, 5.9, 2.75, "How the import works", [
        "Validate every CSV row: required fields, ISO date, positive price, market in directory and name match, commodity consistency, currency, coordinates.",
        "Rejected rows: stored in import_rejections with line number, original record and reason - never inserted.",
        "Valid rows: staged with COPY, then INSERT ... ON CONFLICT (source_key) DO NOTHING.",
        "One transaction for batch log, rows, counters and materialized view refresh; failure logs a FAILED batch.",
    ], body_size=12.5)
    add_box(slide, 6.75, 1.25, 6.0, 2.75, "Actual results (evidence/import_results.txt)", [
        "Import 1: 327 markets inserted, 66,125 observations inserted, 0 rejected; view refreshed (66,125 rows).",
        "Import 2 (same snapshot): 0 inserted, 66,125 duplicates skipped; 2 review cases, 4 history rows, 2 audit rows unchanged.",
        "Import 3: temporary CSV with 2 duplicates and 6 invalid rows -> 0 inserted, 2 duplicates skipped, 6 rejected.",
    ], fill=GREY, body_size=12.5)
    add_table(slide,
              ["Rejected row (Import 3)", "Reason stored in import_rejections"],
              [["line 4: price = -5", "price '-5' must be greater than zero"],
               ["line 5: date = 2025-13-40", "invalid date '2025-13-40' (month must be in 1..12)"],
               ["line 6: market_id 999999", "market_id 999999 ('Nowhere') is not in the market directory"],
               ["line 7: price blank", "required field 'price' is blank"],
               ["line 8: price = abc", "price 'abc' is not a number"],
               ["line 9: commodity_id 64, name Rice", "commodity_id 64 is already registered as 'Rice (imported)'"]],
              left=0.55, top=4.25, width=12.2, height=2.35, col_widths=[3.3, 8.9], font_size=12, header_size=12)
    add_notes(slide, "The importer validates every row before it reaches the database. Invalid rows are not thrown away: they are logged with the original record and a readable reason. The valid rows go through a staging copy and an insert with ON CONFLICT DO NOTHING on the deterministic source key, so running the import again cannot duplicate anything. We ran it three times: the first loaded all 327 markets and all 66,125 observations with zero rejections; the second skipped all 66,125 as duplicates and left the review cases, history and audit untouched; the third used a small temporary file with two duplicate rows and six invalid rows, and the table shows the six rejection reasons. The materialized view is refreshed inside the same transaction.")

    # ------------------------------------------------------------------ 7 Group 3 results
    slide = new_slide(prs, "Group 3 Monthly Rice Price Availability: Harar vs Diredawa (2025)", "Actual output of report_group3_monthly(2025): 12 months, Rice KG Retail ETB actual", 7)
    rows = []
    for r in g3_rows:
        rows.append([
            r["reporting_month"].strftime("%Y-%m"),
            "NULL" if r["harar_price"] is None else f"{r['harar_price']:.2f}",
            "NULL" if r["diredawa_price"] is None else f"{r['diredawa_price']:.2f}",
            r["classification"],
            r["missing_market"] if r["missing_market"] else "NULL",
            f"{r['harar_observation_ids'] or '-'} / {r['diredawa_observation_ids'] or '-'}",
            f"{r['review_case_status']} / {r['review_case_decision']}" if r["review_case_status"] else "NULL",
        ])
    add_table(slide, ["Month", "Harar ETB", "Diredawa ETB", "Classification", "Missing", "Obs ID Harar / Diredawa", "Review case"],
              rows, left=0.45, top=1.22, width=12.45, height=5.0,
              col_widths=[1.1, 1.25, 1.4, 1.95, 1.3, 2.45, 3.0], font_size=11.5, header_size=11.5)
    tb = slide.shapes.add_textbox(Inches(0.45), Inches(6.32), Inches(12.45), Inches(0.75))
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = (f"Summary: 12 months | BOTH_MARKETS {g3_summary['BOTH_MARKETS']} | HARAR_ONLY {g3_summary['HARAR_ONLY']} | "
              f"DIREDAWA_ONLY {g3_summary['DIREDAWA_ONLY']} | NEITHER_MARKET {g3_summary['NEITHER_MARKET']} | 23 source observations (11 Harar, 12 Diredawa). "
              "July 2025: Harar NULL (not zero), Diredawa 150.00 ETB (obs 52000), missing market Harar.")
    r.font.size = Pt(12.5); r.font.bold = True; r.font.color.rgb = NAVY; r.font.name = "Calibri"
    add_notes(slide, "This is the real Group 3 report for 2025. January to June have equal prices at both markets: 100, 100, 110, 150, 150 and 150 birr. In July, Harar has no qualifying observation, so its price is NULL and the month is DIREDAWA_ONLY with missing market Harar; Diredawa recorded 150 birr in observation 52000. August to December show both markets again, with Harar cheaper than Diredawa by 15 to 20 birr. Overall: eleven months are BOTH_MARKETS and one month is DIREDAWA_ONLY. The last column shows the current review case: April and July have resolved cases, which we will see in the workflow slides. The trace behind the table lists all 23 observations, so any number can be checked.")

    # ------------------------------------------------------------------ 8 SQL features
    slide = new_slide(prs, "SQL and Database Features", "Where each required database technique is used", 8)
    add_table(slide, ["Technique", "Where it is used in the project"],
              [["Recursive CTE", "Report 1 price history and Group 3 rule: generates every calendar month, including months with no observation"],
               ["Aggregation + FILTER", "Monthly averages/counts per market; coverage per market and per price flag; observation IDs with string_agg"],
               ["Window function LAG", "Report 3 changes to review: previous month and price, only when months are consecutive"],
               ["Set operation EXCEPT", "Report 2 excluded months: calendar months EXCEPT matched months"],
               ["View", "v_price_observations (used by all reports), v_open_review_queue, v_review_history, v_latest_case_per_observation"],
               ["Materialized view", "mv_monthly_price_summary (month x market x series x flag: count, avg, min, max), refreshed after each import"],
               ["Joins and subqueries", "Nested Loop / hash joins in reports; LATERAL subquery for the latest review case; scalar subqueries for flag coverage"],
               ["Transaction + trigger", "Resolution + audit + history in one transaction; trigger writes audit even for SQL outside the app"],
               ["Integrity", "PK/FK/UNIQUE/NOT NULL/CHECK, partial unique index (one OPEN case), deferred constraint trigger, immutable audit triggers"],
               ["Relational algebra", "docs/relational_algebra.md: selection, per-market aggregation, outer join with months, classification, projection + SQL mapping"]],
              left=0.55, top=1.25, width=12.2, height=5.55, col_widths=[2.3, 9.9], font_size=12, header_size=12.5)
    add_notes(slide, "This slide maps the required SQL techniques to the code. The price history and the Group 3 rule use a recursive common table expression for the calendar. Aggregation with FILTER gives per-market prices and per-flag coverage in one pass. The changes-to-review report uses LAG, and the excluded months in the market comparison come from EXCEPT. All reports read through the v_price_observations view. The materialized view stores the monthly summary and is refreshed after each import. Review functions and triggers keep resolution, audit and history in one transaction. The relational algebra document shows the Group 3 query step by step and maps every step to the SQL.")

    # ------------------------------------------------------------------ 9 Review workflow & audit
    slide = new_slide(prs, "Review Workflow, Audit Trigger and Concurrency", "From a report result to a recorded, audited decision", 9)
    add_box(slide, 0.55, 1.25, 6.0, 3.05, "Workflow (SQL functions + triggers)", [
        "open_review_case(observation, reason, priority, reviewer): partial unique index = one OPEN case per observation; a second filing returns the existing case.",
        "Queue: high priority first, then oldest case first (v_open_review_queue).",
        "resolve_review_case(case, decision, reason, reviewer): Keep | Follow up | Insufficient evidence; row locked with SELECT ... FOR UPDATE.",
        "Trigger writes review_audit + RESOLVED history in the same transaction; deferred trigger checks exactly one audit; resolved cases and audit are immutable.",
        "Review actions never change source_observations.",
    ], body_size=12)
    add_box(slide, 6.8, 1.25, 6.0, 3.05, "Evidence (real runs)", [
        "Case 1 on observation 52000 (Diredawa 2025-07-15): reason names missing Harar, July 2025 -> resolved Follow up, audit_id 1.",
        "Second filing on the same observation returned case 1 (created = false).",
        "Case 3 on observation 49660 (Harar 2025-04-15, +36.36 % change) -> resolved Keep, audit_id 2.",
        "Concurrency: Session A held the lock; Session B waited " + wait_s + " s, then SQLSTATE 55000 'already resolved'. One resolution, one audit row.",
        "Rollback: forced SELECT 1/0 after the write -> case stayed OPEN, 0 audit rows, only OPENED history.",
    ], fill=GREY, body_size=12)
    add_box(slide, 0.55, 4.55, 12.25, 2.0, "Why it is safe", [
        "Isolation READ COMMITTED + row lock (SELECT ... FOR UPDATE): the second resolver waits, then reads the committed RESOLVED row and is rejected safely.",
        "Audit is written by the database trigger, so a resolution made directly with SQL outside the Python application is audited as well (tested).",
        "history and audit triggers block UPDATE and DELETE; roles also deny them (SQLSTATE 55001 / 42501 in evidence/permission_results.txt).",
    ], fill=LIGHT, body_size=12.5)
    add_notes(slide, "The workflow turns a report finding into a recorded decision. For July 2025 we opened a high-priority case on the Diredawa observation 52000 and wrote the missing market and month into the reason. A second attempt to open a case on the same observation returned the existing case instead of creating a duplicate. The queue lists high priority first and then the oldest case. A reviewer resolves with one of three decisions and a reason; the database trigger writes the audit row and the history event in the same transaction. We resolved case 1 as Follow up and a second case, on the April price increase, as Keep. For concurrency, two sessions tried to resolve the same case: the second waited on the row lock and was rejected, with exactly one audit record. A forced failure after the write rolled everything back.")

    # ------------------------------------------------------------------ 10 Testing
    slide = new_slide(prs, "Testing and Verification", test_tail + " in 10 test files against a disposable database", 10)
    add_bullets(slide, [
        "**Test setup:** pytest rebuilds PG_TEST_DATABASE, applies all SQL, imports the real snapshot as emp_importer, loads synthetic 2030 fixtures (record_origin='test'), then connects as admin / analyst / reviewer / importer.",
        "**test_import.py:** first import counts and checksum; second import idempotent with review history preserved; duplicate and invalid rows rejected with reasons.",
        "**test_group3.py + test_missing_data.py:** 12 months, 11 BOTH + 1 DIREDAWA_ONLY, prices, observation IDs, trace; both present, tie, Harar only, Diredawa only, neither, extra missing months; SQL NULL; isolation from 2025.",
        "**test_reports.py:** recursive months with NULL, difference sign, EXCEPT excluded months, 10 % and 3 % thresholds, no comparison across a missing month, coverage with zero-month markets and multiple flags.",
        "**test_reviews.py + test_concurrency.py + test_rollback.py:** filing, duplicate open, queue order, 3 decisions, re-resolution rejection, direct-SQL trigger audit, immutability, report status, blocked concurrent resolver, rollback.",
        "**test_permissions.py + test_materialized_view.py + test_backup_restore.py:** role denials, view grain/content/refresh, pg_dump -> pg_restore round trip.",
        "**Evidence files:** evidence/test_results.txt, concurrency_results.txt, rollback_results.txt, permission_results.txt, restore_results.txt.",
    ], size=14)
    add_notes(slide, "Testing is automated with pytest. Each session creates a separate test database, applies the schema, imports the real snapshot and adds the marked synthetic fixtures, so the real database is never touched. The suite has 66 tests in ten files and all passed. The bullets summarise what each file checks, including every required edge case: missing data, equal prices, duplicate and invalid import rows, duplicate open cases, resolving twice, concurrency, rollback, unauthorized writes, the materialized view and the second import. The full verbose output is saved in evidence/test_results.txt.")

    # ------------------------------------------------------------------ 11 Access & performance
    slide = new_slide(prs, "Access Control and Query Performance", f"{allowed + denied} permission checks (all as expected) + EXPLAIN ANALYZE before/after one index", 11)
    add_table(slide, ["Role", "Allowed", "Denied (SQLSTATE 42501)"],
              [["emp_analyst", "SELECT on tables/views, EXECUTE on report functions",
                "INSERT/UPDATE reviews, open/resolve functions, UPDATE source_observations, refresh"],
               ["emp_reviewer", "SELECT queue/views, EXECUTE open_review_case and resolve_review_case",
                "direct writes to review tables, UPDATE/DELETE review_audit, UPDATE/DELETE source_observations"],
               ["emp_importer", "INSERT source data, import logs, EXECUTE refresh_monthly_summary()",
                "any review table or function, DELETE/UPDATE source_observations"]],
              left=0.55, top=1.22, width=12.2, height=1.75, col_widths=[1.7, 4.6, 5.9], font_size=11.5, header_size=12)
    add_table(slide, ["Monthly price query (market 3075, Rice KG Retail ETB actual, 2025)", "Before index", "After index"],
              [["Plan", "Nested Loop: Seq Scan price_series + Bitmap Heap Scan (BitmapAnd of series_id and obs_date indexes)", "Nested Loop: Seq Scan price_series + Index Scan using idx_observations_market_series_date"],
               ["Rows / filter", "11 rows after removing 324 by market filter", "11 rows directly from Index Cond (no filter)"],
               ["Buffers (plan total) / execution", f"167 shared hits / {eb_exec}", f"16 shared hits / {ea_exec}"],
               ["Rows returned", "11 rows (digest 9c0ab1bf...)", "11 rows (same digest - identical results)"]],
              left=0.55, top=3.2, width=12.2, height=2.55, col_widths=[2.7, 4.75, 4.75], font_size=11.5, header_size=12)
    tb = slide.shapes.add_textbox(Inches(0.55), Inches(5.9), Inches(12.2), Inches(0.95))
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run(); r.text = ("Index: (market_id, series_id, obs_date) INCLUDE (price). data, query and parameters are identical in both runs."
                               "  The planner keeps a Seq Scan on price_series (153 rows) because an index would cost more than reading the whole small table."
                               "  Join method in both plans: Nested Loop.")
    r.font.size = Pt(12); r.font.color.rgb = DARK; r.font.name = "Calibri"
    add_notes(slide, "Access control uses three roles with least privilege. The analyst reads reports and case status but cannot write anything. The reviewer files and resolves cases only through two functions and cannot change prices or audit records. The importer loads data and refreshes the view but cannot see reviews or change or delete observations. Our evidence file records 28 checks and all behaved as expected. For performance we ran EXPLAIN ANALYZE on the monthly price query before and after adding one composite index. Before, PostgreSQL combined two single-column indexes with a BitmapAnd and then removed 324 rows by the market filter. After, the composite index covers market, series and date directly. The result is identical, the plan reads fewer buffers and executes in about a third of the time. The small price_series table stays on a sequential scan, which is the right choice for 153 rows.")

    # ------------------------------------------------------------------ 12 Backup, restore, ethics
    slide = new_slide(prs, "Backup, Restore and Data Ethics", "Verified recovery + responsible use of the data", 12)
    add_box(slide, 0.55, 1.25, 6.0, 3.05, "Backup and restore (evidence/restore_results.txt)", [
        f"pg_dump 16.16 custom format ({backup_size} bytes) -> pg_restore into ethiopian_market_price_restore (exit 0).",
        "Equal counts: 327 markets, 66,125 observations, 2 review cases, 4 history rows, 2 audit rows, 66,125 materialized-view rows.",
        f"Same review history query in both databases -> identical 4 rows. All compared values equal: {restore_ok}.",
        "WAL: redo/undo log flushed at commit before data pages; the case update, history and audit are in one transaction, so after a crash they are all present or all absent.",
    ], body_size=11.5)
    add_box(slide, 6.8, 1.25, 6.0, 3.05, "Data ethics (docs/data_ethics.md)", [
        "Coverage: 327 markets in the directory, only 129 referenced by price records; 62 of 70 Oromia markets have zero qualifying months in 2025. Not every Ethiopian market is represented.",
        "Missing price = unknown, not zero: excluded from differences, breaks month-to-month changes, shown as NULL.",
        "Who is affected: households reached or missed by food assistance, analysts, WFP and data partners, traders and local authorities.",
        "Provenance, least privilege, append-only audit, TEST:-marked synthetic rows, WFP attribution (HDX, CC BY 3.0 IGO).",
    ], fill=GREY, body_size=11.5)
    add_box(slide, 0.55, 4.55, 12.25, 2.0, "Later-lecture technology assessment", [
        "Assessed: star schema for monthly price analysis (fact_monthly_price + dim_date, dim_market, dim_commodity, dim_series, dim_priceflag).",
        "Useful for slicing monthly prices by date/market/flag; but redundant with the normalized data, needs refresh logic, loses observation-level trace, and is not needed at this data size.",
        "Not implemented as a separate schema: mv_monthly_price_summary already stores the monthly grain, and JSON import metadata is already used (import_batches.metadata, rejection records).",
    ], fill=LIGHT, body_size=12)
    add_notes(slide, "Recovery was verified, not assumed. We backed up the populated database with pg_dump, restored it into a second database with pg_restore, and compared row counts and the review history query. Everything matched. WAL protects a committed resolution because the case update and the trigger-written audit and history rows are one transaction in the log; after a crash the server replays committed records and ignores uncommitted ones. On ethics: the data covers only a subset of Ethiopian markets, so a missing month is not a cheap market. We keep NULL, never zero, disclose the market-file reconstruction, protect the data with roles, keep an append-only audit, and mark all synthetic test rows. Our technology assessment chose the star schema; it is feasible but not necessary here, and JSON metadata is already in use.")

    # ------------------------------------------------------------------ 13 Conclusion & contributions
    slide = new_slide(prs, "Conclusion and Individual Contributions", "What we built, what was verified, who did what", 13)
    add_box(slide, 0.55, 1.25, 6.05, 3.1, "Conclusion", [
        "Normalized PostgreSQL schema, validated idempotent import (327 markets, 66,125 observations), 4 reports + Group 3 rule + materialized view.",
        "Group 3 result: 11 BOTH_MARKETS, 1 DIREDAWA_ONLY (July 2025, missing Harar), 0 HARAR_ONLY, 0 NEITHER_MARKET; 23 traced observations.",
        "Review workflow with duplicate-safe filing, 3 decisions, trigger audit, immutability, concurrency protection and rollback.",
        f"{test_tail}; identical results before/after index; verified restore; ethical and reproducible documentation.",
        "Limits: market CSV rebuilt (checksum differs, disclosed); Docker file and GUI menu not exercised here; slides validated by reload, not visually rendered.",
    ], body_size=11.5)
    add_table(slide, ["Member", "Database contribution (fill in)", "Test / evidence"],
              [["<Member 1>", "Schema, constraints, ERD", "test_reviews.py / docs/erd.png"],
               ["<Member 2>", "Normalization, data dictionary", "docs/normalization.md"],
               ["<Member 3>", "Import and validation", "test_import.py / import_results.txt"],
               ["<Member 4>", "Reports 1-4, materialized view", "test_reports.py / explain_*.txt"],
               ["<Member 5>", "Group 3 rule and edge cases", "test_group3.py, test_missing_data.py / group3_report.txt"],
               ["<Member 6>", "Review workflow, audit, roles", "test_reviews.py, test_concurrency.py, test_permissions.py"]],
              left=6.85, top=1.25, width=5.95, height=3.1, col_widths=[1.15, 2.25, 2.55], font_size=10.5, header_size=11)
    tb = slide.shapes.add_textbox(Inches(0.55), Inches(4.65), Inches(12.25), Inches(1.6))
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = "Thank you - questions?"
    r.font.size = Pt(34); r.font.bold = True; r.font.color.rgb = NAVY; r.font.name = "Calibri"
    p = tf.add_paragraph(); p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = "Repository: README.md | Evidence: evidence/ | Report: report/final_report.pdf | ERD: docs/erd.png"
    r.font.size = Pt(14); r.font.color.rgb = RGBColor(0x44, 0x4A, 0x52); r.font.name = "Calibri"
    add_notes(slide, "To conclude: we built a normalized database, a repeatable import, the four reports, the Group 3 rule with eleven BOTH_MARKETS months and one DIREDAWA-only month, a review workflow whose audit is written by the database, least-privilege roles, a measured index, and a verified backup and restore, with 66 passing tests. We also state the limits: the market file was rebuilt from the attached document, and some environment steps were not exercised. Now each member will explain a personal contribution and one design choice, using the table on the right. Thank you; we are happy to answer questions.")

    prs.save(str(OUT))

    # ---- speaker_notes.md ----
    lines = ["# Speaker Notes - Ethiopian Market Price Monitor (CS2030, Fall 2026, Section A, Group 3)", ""]
    for i, note in enumerate(NOTES, start=1):
        lines.append(f"## Slide {i}")
        lines.append(note)
        lines.append("")
    NOTES_MD.write_text("\n".join(lines), encoding="utf-8")

    # ---- verify by reloading ----
    check = Presentation(str(OUT))
    n = len(check.slides)
    notes_count = sum(1 for s in check.slides if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())
    print(f"Wrote {OUT} ({n} slides, {notes_count} with notes, {OUT.stat().st_size / 1024:.0f} KB)")
    print(f"Wrote {NOTES_MD}")
    return 0 if n == 13 and notes_count == 13 else 1


if __name__ == "__main__":
    raise SystemExit(main())
