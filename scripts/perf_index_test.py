"""EXPLAIN ANALYZE before and after adding idx_observations_market_series_date.

The query, the data and the parameters are identical in both runs. The "before"
state is produced by dropping the index; the "after" state recreates it.
Writes evidence/explain_before.txt and evidence/explain_after.txt.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import db  # noqa: E402
from src.config import load_settings  # noqa: E402
from src.formatting import format_table  # noqa: E402

EVIDENCE = ROOT / "evidence"
EVIDENCE.mkdir(exist_ok=True)

INDEX_NAME = "idx_observations_market_series_date"
INDEX_DDL = ("CREATE INDEX idx_observations_market_series_date "
             "ON source_observations (market_id, series_id, obs_date) INCLUDE (price)")

# Monthly prices for one market and one series: the core of Report 1 (Price history)
# and of the Group 3 rule. Parameters are fixed for both runs.
QUERY = """
SELECT date_trunc('month', o.obs_date)::date AS month,
       round(avg(o.price), 2)              AS avg_price,
       count(*)                            AS observation_count,
       string_agg(o.observation_id::text, ',' ORDER BY o.observation_id) AS observation_ids
FROM source_observations o
JOIN price_series s ON s.series_id = o.series_id
WHERE o.market_id = %s
  AND s.commodity_id = %s AND s.unit = %s AND s.pricetype = %s
  AND s.currency = %s AND s.priceflag = %s
  AND o.obs_date >= %s AND o.obs_date < %s
GROUP BY 1
ORDER BY 1
"""
PARAMS = (3075, 52, "KG", "Retail", "ETB", "actual", date(2025, 1, 1), date(2026, 1, 1))
PARAM_TEXT = {"market_id": 3075, "commodity_id": 52, "unit": "KG", "pricetype": "Retail",
              "currency": "ETB", "priceflag": "actual", "from": "2025-01-01", "to_exclusive": "2026-01-01"}


def result_digest(rows: list[dict]) -> str:
    payload = json.dumps(rows, default=str, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def run_query(conn) -> tuple[list[dict], list[str]]:
    rows = db.fetch_all(conn, QUERY, PARAMS)
    with conn.cursor() as cur:
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + QUERY, PARAMS)
        plan = [list(r.values())[0] for r in cur.fetchall()]
    conn.commit()
    return rows, plan


def index_state(admin_conn) -> list[dict]:
    return db.fetch_all(
        admin_conn,
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'source_observations' ORDER BY indexname",
    )


def write_evidence(path: Path, title: str, rows: list[dict], plan: list[str], admin_conn, index_present: bool) -> None:
    indexes = index_state(admin_conn)
    lines = [
        "=" * 78,
        title,
        f"Run at {datetime.now(timezone.utc).isoformat(timespec='seconds')} (UTC) by role emp_analyst",
        "=" * 78,
        "",
        "Report query (Report 1 / Group 3 core query, parameters are bound):",
        QUERY.strip(),
        "",
        "Parameters: " + json.dumps(PARAM_TEXT),
        f"Index {INDEX_NAME} present: {index_present}",
        "",
        "Indexes on source_observations at this moment:",
        format_table(["indexname", "indexdef"], indexes),
        "",
        f"Result digest (sha256 of the JSON rows): {result_digest(rows)}",
        "Result rows:",
        format_table(["month", "avg_price", "observation_count", "observation_ids"], rows),
        "",
        "EXPLAIN (ANALYZE, BUFFERS) output:",
        "\n".join(plan),
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    settings = load_settings()
    name = settings.admin.dbname + "_perf_probe"  # noqa: F841 - kept for clarity only
    admin = db.connect(settings.admin, autocommit=True)
    analyst = db.connect(settings.analyst, autocommit=True)
    try:
        obs = db.fetch_one(analyst, "SELECT count(*) AS n FROM source_observations")["n"]
        if obs == 0:
            print("The main database is empty. Run setup_db.py, import, and the evidence script first.")
            return 1

        # BEFORE: drop the studied index and refresh statistics.
        admin.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
        admin.execute("ANALYZE source_observations")
        admin.execute("ANALYZE price_series")
        rows_before, plan_before = run_query(analyst)
        write_evidence(EVIDENCE / "explain_before.txt",
                       "EXPLAIN ANALYZE - BEFORE adding " + INDEX_NAME, rows_before, plan_before, admin, False)

        # AFTER: create the index and refresh statistics.
        admin.execute(INDEX_DDL)
        admin.execute("ANALYZE source_observations")
        rows_after, plan_after = run_query(analyst)
        write_evidence(EVIDENCE / "explain_after.txt",
                       "EXPLAIN ANALYZE - AFTER adding " + INDEX_NAME, rows_after, plan_after, admin, True)

        same = rows_before == rows_after
        print(f"Rows before: {len(rows_before)}, after: {len(rows_after)}, identical results: {same}")
        print(f"Digest before: {result_digest(rows_before)}")
        print(f"Digest after : {result_digest(rows_after)}")
        print("\n--- BEFORE plan ---")
        print("\n".join(plan_before))
        print("\n--- AFTER plan ---")
        print("\n".join(plan_after))
        return 0 if same else 1
    finally:
        admin.close()
        analyst.close()


if __name__ == "__main__":
    raise SystemExit(main())
