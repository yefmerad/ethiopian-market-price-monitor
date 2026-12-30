"""Repeatable import: counts, idempotency, duplicate and invalid rows, review preservation."""
from __future__ import annotations

import csv
from pathlib import Path

from src import db, reviews
from src.importer import run_import

PRICES_SHA256 = "22df31f0f8feeb960baff7aa8addb97c349fe20568f997e12ae660780ae4fc5f"
SERIES_FILTER = (
    "SELECT o.observation_id FROM source_observations o JOIN price_series s ON s.series_id = o.series_id "
    "WHERE o.record_origin = 'wfp' AND o.obs_date = '2025-01-15' AND o.market_id = 3075 "
    "AND s.commodity_id = 52 AND s.unit = 'KG' AND s.pricetype = 'Retail' "
    "AND s.currency = 'ETB' AND s.priceflag = 'actual'"
)


def test_first_import_counts_and_checksum(first_import):
    r = first_import
    assert r.status == "COMPLETED"
    assert r.rows_read_markets == 327
    assert r.markets_inserted == 327
    assert r.markets_skipped == 0
    assert r.markets_rejected == 0
    assert r.rows_read_prices == 66125
    assert r.observations_inserted == 66125
    assert r.observations_rejected == 0
    assert r.observations_duplicate == 0
    assert r.prices_sha256 == PRICES_SHA256
    assert "Refreshed mv_monthly_price_summary" in r.mv_refresh


def test_database_totals_after_first_import(admin_conn):
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM markets")["n"] == 327
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"] == 66125
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'test'")["n"] == 7
    assert db.fetch_one(admin_conn, "SELECT count(DISTINCT market_id) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"] == 129
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM commodities")["n"] == 96
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM price_flags")["n"] == 3
    row = db.fetch_one(admin_conn, "SELECT count(*) AS n FROM import_rejections WHERE batch_id = "
                                   "(SELECT min(batch_id) FROM import_batches WHERE status = 'COMPLETED')")
    assert row["n"] == 0
    batch = db.fetch_one(admin_conn, "SELECT * FROM import_batches WHERE status = 'COMPLETED' ORDER BY batch_id LIMIT 1")
    assert batch["observations_inserted"] == 66125
    assert batch["prices_sha256"] == PRICES_SHA256
    assert batch["imported_by"] == "emp_importer"
    assert batch["metadata"]["snapshot"] == "2026-11-28"


def test_second_import_is_idempotent_and_preserves_review_history(test_settings, admin_conn, obs_lookup):
    # A review case with a resolution exists before the second import.
    with db.connection(test_settings.reviewer) as rconn:
        case = reviews.open_case(rconn, obs_lookup("2025-07-15", 472), "Preservation test before second import", "high", "pytest_reviewer")
        case_id = case["case_id"]
        if case["created"]:
            reviews.resolve_case(rconn, case_id, "Follow up", "Preservation test resolution", "pytest_reviewer")

    before = {
        "wfp_obs": db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"],
        "case": db.fetch_one(admin_conn, "SELECT status, decision, resolved_by, resolved_at FROM review_cases WHERE case_id = %s", (case_id,)),
        "history": db.fetch_one(admin_conn, "SELECT count(*) AS n FROM review_case_history WHERE case_id = %s", (case_id,))["n"],
        "audit": db.fetch_one(admin_conn, "SELECT count(*) AS n FROM review_audit WHERE case_id = %s", (case_id,))["n"],
        "mv_rows": db.fetch_one(admin_conn, "SELECT count(*) AS n FROM mv_monthly_price_summary")["n"],
    }
    assert before["case"]["status"] == "RESOLVED"
    assert before["history"] == 2
    assert before["audit"] == 1

    report = run_import(
        test_settings.importer,
        prices_path=test_settings.data_dir / "wfp_food_prices_eth.csv",
        markets_path=test_settings.data_dir / "wfp_markets_eth.csv",
    )

    assert report.status == "COMPLETED"
    assert report.rows_read_prices == 66125
    assert report.observations_inserted == 0
    assert report.observations_duplicate == 66125
    assert report.duplicates_already_present == 66125
    assert report.duplicates_within_file == 0
    assert report.observations_rejected == 0
    assert report.markets_inserted == 0
    assert report.markets_skipped == 327

    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"] == before["wfp_obs"]
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM review_cases WHERE observation_id = (SELECT observation_id FROM review_cases WHERE case_id = %s)", (case_id,))["n"] >= 1
    after_case = db.fetch_one(admin_conn, "SELECT status, decision, resolved_by, resolved_at, resolution_reason FROM review_cases WHERE case_id = %s", (case_id,))
    assert after_case["status"] == "RESOLVED"
    assert after_case["decision"] == before["case"]["decision"]
    assert after_case["resolved_by"] == before["case"]["resolved_by"]
    assert after_case["resolved_at"] == before["case"]["resolved_at"]
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM review_case_history WHERE case_id = %s", (case_id,))["n"] == before["history"]
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM review_audit WHERE case_id = %s", (case_id,))["n"] == before["audit"]
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM mv_monthly_price_summary")["n"] == before["mv_rows"]

    batch = db.fetch_one(admin_conn, "SELECT * FROM import_batches WHERE batch_id = %s", (report.batch_id,))
    assert batch["observations_inserted"] == 0
    assert batch["observations_duplicate"] == 66125
    assert batch["status"] == "COMPLETED"


def test_duplicate_and_invalid_rows_are_rejected_with_reasons(test_settings, admin_conn, tmp_path):
    # Take one real qualifying row from the snapshot and build test variants from it.
    with open(test_settings.data_dir / "wfp_food_prices_eth.csv", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        real_row = next(
            r for r in reader
            if r["date"] == "2025-01-15" and r["market_id"] == "3075" and r["commodity"] == "Rice"
            and r["unit"] == "KG" and r["pricetype"] == "Retail" and r["priceflag"] == "actual"
        )

    def variant(**changes):
        row = dict(real_row)
        row.update(changes)
        return row

    rows = [
        variant(),                                    # duplicate of an existing observation
        variant(),                                    # repeated inside the same file
        variant(price="-5"),                          # invalid: negative price
        variant(date="2025-13-40"),                   # invalid: impossible date
        variant(market_id="999999", market="Nowhere"),  # invalid: unknown market
        variant(price=""),                            # invalid: blank price
        variant(price="abc"),                         # invalid: not a number
        variant(commodity_id="64"),                   # invalid: commodity_id belongs to 'Rice (imported)'
        variant(market="Harare"),                     # invalid: name does not match market_id 3075
    ]
    bad_csv = tmp_path / "prices_duplicate_and_invalid.csv"
    with open(bad_csv, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    before = db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"]
    report = run_import(test_settings.importer, prices_path=bad_csv, markets_path=test_settings.data_dir / "wfp_markets_eth.csv")

    assert report.rows_read_prices == 9
    assert report.observations_inserted == 0
    assert report.observations_duplicate == 2
    assert report.duplicates_already_present == 2
    assert report.duplicates_within_file == 0
    assert report.observations_rejected == 7
    assert report.markets_skipped == 327 and report.markets_inserted == 0

    reasons = [r.reason for r in report.rejections]
    assert len(reasons) == 7
    assert any("greater than zero" in r for r in reasons)
    assert any("invalid date" in r for r in reasons)
    assert any("not in the market directory" in r for r in reasons)
    assert any("required field 'price' is blank" in r for r in reasons)
    assert any("is not a number" in r for r in reasons)
    assert any("already registered as 'Rice (imported)'" in r for r in reasons)
    assert any("does not match the market directory name" in r for r in reasons)

    stored = db.fetch_all(
        admin_conn,
        "SELECT line_number, reason, record FROM import_rejections WHERE batch_id = %s ORDER BY line_number",
        (report.batch_id,),
    )
    assert len(stored) == 7
    assert all(row["reason"].strip() for row in stored)
    assert stored[0]["line_number"] == 4 and stored[0]["record"]["price"] == "-5"
    assert db.fetch_one(admin_conn, "SELECT count(*) AS n FROM source_observations WHERE record_origin = 'wfp'")["n"] == before
    batch = db.fetch_one(admin_conn, "SELECT status, observations_rejected, observations_inserted FROM import_batches WHERE batch_id = %s", (report.batch_id,))
    assert batch == {"status": "COMPLETED", "observations_rejected": 7, "observations_inserted": 0}
