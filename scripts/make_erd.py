"""Render the Entity-Relationship Diagram to docs/erd.png (matplotlib, no external tools).

The editable diagram source is docs/erd_source/erd.dot (Graphviz DOT).
Run:  python scripts/make_erd.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DOCS.mkdir(exist_ok=True)

CANVAS_W, CANVAS_H = 124.0, 105.0
LINE_H = 2.35
FONT = 8.2
TITLE_COLOR = "#1f3b57"
HEADER_COLOR = "#dbe7f3"
BODY_COLOR = "#ffffff"
LINE_COLOR = "#2c3e50"
TAG_COLORS = {"PK": "#b8860b", "FK": "#1f6fb2", "UQ": "#6b6b6b", "": "#444444"}

# (key, x_left, y_top, width, title, rows[(tag, text)])
ENTITIES = [
    ("commodities", 2, 97.5, 24, "commodities", [
        ("PK", "commodity_id  INTEGER"),
        ("UQ", "commodity  TEXT"),
        ("", "category  TEXT"),
    ]),
    ("price_flags", 2, 82.5, 24, "price_flags", [
        ("PK", "priceflag  TEXT"),
        ("", "description  TEXT NULL"),
    ]),
    ("markets", 2, 71.0, 24, "markets", [
        ("PK", "market_id  INTEGER"),
        ("", "market  TEXT"),
        ("", "countryiso3  CHAR(3)"),
        ("", "admin1  TEXT NULL"),
        ("", "admin2  TEXT NULL"),
        ("", "latitude  NUMERIC(9,6) NULL"),
        ("", "longitude  NUMERIC(9,6) NULL"),
    ]),
    ("price_series", 31, 97.5, 27, "price_series", [
        ("PK", "series_id  INTEGER"),
        ("FK", "commodity_id -> commodities"),
        ("", "unit  TEXT"),
        ("", "pricetype  TEXT"),
        ("", "currency  CHAR(3)"),
        ("FK", "priceflag -> price_flags"),
        ("UQ", "(commodity_id, unit, pricetype,"),
        ("", " currency, priceflag)"),
    ]),
    ("import_batches", 31, 76.0, 27, "import_batches", [
        ("PK", "batch_id  BIGINT"),
        ("", "status  RUNNING|COMPLETED|FAILED"),
        ("", "imported_by  TEXT"),
        ("", "prices_file  prices_sha256"),
        ("", "markets_file  markets_sha256"),
        ("", "rows_read_*  inserted / skipped /"),
        ("", "rejected counts  error_message"),
        ("", "started_at  finished_at"),
        ("", "metadata  JSONB"),
    ]),
    ("import_rejections", 31, 45.0, 27, "import_rejections", [
        ("PK", "rejection_id  BIGINT"),
        ("FK", "batch_id -> import_batches"),
        ("", "source_file  line_number"),
        ("", "record  JSONB"),
        ("", "reason  TEXT"),
    ]),
    ("source_observations", 64, 83.5, 30, "source_observations", [
        ("PK", "observation_id  BIGINT"),
        ("UQ", "source_key  TEXT  wfp:<sha256>|TEST:*"),
        ("", "obs_date  DATE"),
        ("FK", "market_id -> markets"),
        ("FK", "series_id -> price_series"),
        ("", "price  NUMERIC(12,2) CHECK > 0"),
        ("", "usdprice  NUMERIC(12,4) NULL"),
        ("FK", "import_batch_id -> import_batches"),
        ("", "record_origin  CHECK wfp|test"),
        ("", "created_at  TIMESTAMPTZ"),
    ]),
    ("review_cases", 99, 97.5, 23, "review_cases", [
        ("PK", "case_id  BIGINT"),
        ("FK", "observation_id -> source_observations"),
        ("", "opened_by  opened_at"),
        ("", "reason  TEXT"),
        ("", "priority  CHECK high|normal"),
        ("", "status  CHECK OPEN|RESOLVED"),
        ("", "resolved_by  resolved_at  NULL"),
        ("", "decision  NULL | Keep | Follow up |"),
        ("", "  Insufficient evidence"),
        ("", "resolution_reason  TEXT NULL"),
        ("UQ", "partial UNIQUE (observation_id)"),
        ("", "  WHERE status = 'OPEN'"),
    ]),
    ("review_case_history", 99, 60.0, 23, "review_case_history", [
        ("PK", "history_id  BIGINT"),
        ("FK", "case_id -> review_cases"),
        ("", "action  OPENED | RESOLVED"),
        ("", "actor  action_at"),
        ("", "priority  reason  decision"),
        ("", "details  TEXT"),
        ("", "append-only (trigger)"),
    ]),
    ("review_audit", 99, 34.5, 23, "review_audit", [
        ("PK", "audit_id  BIGINT"),
        ("FK", "case_id -> review_cases  UQ"),
        ("FK", "observation_id -> source_observations"),
        ("", "reviewer  decision"),
        ("", "resolution_reason  TEXT"),
        ("", "audited_at  TIMESTAMPTZ"),
        ("", "written by trigger only;"),
        ("", "append-only (trigger)"),
    ]),
]


def entity_height(rows) -> float:
    return (len(rows) + 1) * LINE_H + 1.1


def draw_entity(ax, x, top, width, title, rows):
    height = entity_height(rows)
    ax.add_patch(FancyBboxPatch((x, top - height), width, height,
                                boxstyle="round,pad=0,rounding_size=0.6",
                                linewidth=1.3, edgecolor=LINE_COLOR, facecolor=BODY_COLOR, zorder=2))
    header_h = LINE_H + 0.5
    ax.add_patch(FancyBboxPatch((x, top - header_h), width, header_h,
                                boxstyle="round,pad=0,rounding_size=0.6",
                                linewidth=1.3, edgecolor=LINE_COLOR, facecolor=HEADER_COLOR, zorder=3))
    ax.text(x + width / 2, top - header_h / 2 - 0.05, title, ha="center", va="center",
            fontsize=FONT + 1.6, fontweight="bold", color=TITLE_COLOR, zorder=4, family="DejaVu Sans")
    y = top - header_h - 0.55
    for tag, text in rows:
        color = TAG_COLORS.get(tag, TAG_COLORS[""])
        if tag:
            ax.text(x + 0.8, y, tag, ha="left", va="top", fontsize=FONT - 0.9, fontweight="bold",
                    color=color, zorder=4, family="DejaVu Sans Mono")
        ax.text(x + 4.2, y, text, ha="left", va="top", fontsize=FONT, color="#1b1b1b",
                zorder=4, family="DejaVu Sans Mono")
        y -= LINE_H
    return height


def connector(ax, points, label_start, label_end, start_xy, end_xy, dashed=False):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    ax.plot(xs, ys, color=LINE_COLOR, linewidth=1.35, zorder=1,
            linestyle=(0, (4, 3)) if dashed else "-")
    ax.text(start_xy[0], start_xy[1], label_start, fontsize=FONT, fontweight="bold",
            ha="center", va="center", color="#8b1a1a", zorder=5,
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))
    ax.text(end_xy[0], end_xy[1], label_end, fontsize=FONT, fontweight="bold",
            ha="center", va="center", color="#0b4f6c", zorder=5,
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))


def main() -> None:
    fig, ax = plt.subplots(figsize=(25, 21), dpi=110)
    ax.set_xlim(0, CANVAS_W)
    ax.set_ylim(0, CANVAS_H)
    ax.axis("off")

    ax.text(CANVAS_W / 2, 103.3,
            "Ethiopian Market Price Monitor - Entity Relationship Diagram (CS2030, Section A, Group 3)",
            ha="center", va="center", fontsize=17, fontweight="bold", color=TITLE_COLOR)
    ax.text(CANVAS_W / 2, 101.2,
            "10 relations | 1:M relationships shown as 1 (parent) to 0..N / 1..N (child) | PK primary key, FK foreign key, UQ unique",
            ha="center", va="center", fontsize=10.5, color="#444444")

    for key, x, top, width, title, rows in ENTITIES:
        draw_entity(ax, x, top, width, title, rows)

    # 1. commodities 1 ---- 0..N price_series
    connector(ax, [(26, 93.0), (31, 93.0)], "1", "0..N", (27.5, 94.4), (29.6, 94.4))
    # 2. price_flags 1 ---- 0..N price_series
    connector(ax, [(26, 79.2), (31, 79.2)], "1", "0..N", (27.5, 80.6), (29.6, 80.6))
    # 3. price_series 1 ---- 0..N source_observations
    connector(ax, [(58, 81.5), (64, 81.5)], "1", "0..N", (60.2, 82.9), (62.6, 82.9))
    # 4. import_batches 1 ---- 0..N source_observations
    connector(ax, [(58, 69.0), (64, 69.0)], "1", "0..N", (60.2, 70.4), (62.6, 70.4))
    # 5. import_batches 1 ---- 0..N import_rejections
    connector(ax, [(44.5, 56.3), (44.5, 45.0)], "1", "0..N", (42.6, 54.2), (42.6, 47.2))
    # 6. markets 1 ---- 0..N source_observations (routed below the middle column)
    connector(ax, [(26, 55.0), (29.0, 55.0), (29.0, 24.0), (74.0, 24.0), (74.0, 56.15)],
              "1", "0..N", (27.2, 56.6), (75.9, 54.6))
    # 7. source_observations 1 ---- 0..N review_cases
    connector(ax, [(94, 75.0), (99, 75.0)], "1", "0..N", (96.0, 76.4), (97.6, 76.4))
    # 8. review_cases 1 ---- 1..N review_case_history
    connector(ax, [(110.5, 66.6), (110.5, 60.0)], "1", "1..N", (108.6, 64.9), (108.6, 61.6))
    # 9. review_cases 1 ---- 0..1 review_audit (routed on the left of the right column)
    connector(ax, [(99, 71.0), (96.0, 71.0), (96.0, 25.0), (99, 25.0)],
              "1", "0..1", (97.8, 72.4), (97.8, 23.6))

    # Notes / participation constraints / legend
    notes = [
        "PARTICIPATION CONSTRAINTS",
        "- Every source_observations row refers to exactly one market, one price series and one import batch (total participation on the child side; FK NOT NULL).",
        "- A market, a price series or an import batch can have 0..N observations (partial participation on the parent side).",
        "- Every review_cases row refers to exactly one source observation; an observation can have 0..N cases over time, but at most ONE with status = 'OPEN'.",
        "- Every review_cases row has 1..N review_case_history rows (min 1: the OPENED event written by trigger; a resolved case has 2: OPENED and RESOLVED).",
        "- review_cases -> review_audit is 0..1: an OPEN case has none; a RESOLVED case has exactly one, written by trigger trg_review_cases_resolution_audit (checked by deferred constraint trigger).",
        "- review_audit.observation_id also references source_observations (denormalised copy of review_cases.observation_id for audit lookups).",
        "- import_batches -> import_rejections is 0..N (partial on the child side: a clean import has no rejected rows).",
        "- commodities -> price_series and price_flags -> price_series are 1 to 0..N; the natural key (commodity_id, unit, pricetype, currency, priceflag) is unique.",
        "",
        "CARDINALITY: 1 = exactly one parent | 0..N = zero or more children | 1..N = one or more children | 0..1 = zero or one.",
        "The source WFP price CSV has no observation identifier; observation_id is a generated surrogate key and source_key is the deterministic key of the source natural key.",
    ]
    y = 20.5
    for i, line in enumerate(notes):
        weight = "bold" if i == 0 else "normal"
        size = 10.5 if i == 0 else 9.6
        color = TITLE_COLOR if i == 0 else "#222222"
        ax.text(2, y, line, ha="left", va="top", fontsize=size, fontweight=weight, color=color)
        y -= 1.45 if i > 0 else 1.7

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    out = DOCS / "erd.png"
    fig.savefig(out, dpi=110, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
