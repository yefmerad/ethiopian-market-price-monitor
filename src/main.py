"""Command-line interface for the Ethiopian Market Price Monitor.

Run `python -m src.main --help` for the command list, or
`python -m src.main interactive` for the menu.

Each command connects with the least-privilege role it needs:
  import                         -> emp_importer
  reports, traces, listings      -> emp_analyst
  open-case, queue, resolve, ... -> emp_reviewer
The administrator role is only used by setup scripts.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

import psycopg

from . import db, group3, importer, reports, reviews
from .config import GROUP3, Settings, load_settings
from .formatting import format_table

DEFAULT_FROM = "2025-01-01"
DEFAULT_TO = "2025-12-31"


# ---------------------------------------------------------------------------
# Argument helpers
# ---------------------------------------------------------------------------
def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date '{text}' (expected YYYY-MM-DD)") from exc


def _decimal(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"invalid number '{text}'") from exc
    if value < 0:
        raise argparse.ArgumentTypeError("the value must be zero or greater")
    return value


def _flags(text: str) -> list[str]:
    flags = [f.strip() for f in text.split(",") if f.strip()]
    if not flags:
        raise argparse.ArgumentTypeError("at least one price flag is required")
    return flags


def _add_series_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("series (default: Group 3 Rice series)")
    group.add_argument("--commodity-id", type=int, default=GROUP3["commodity_id"], help="source commodity_id (default 52 = Rice)")
    group.add_argument("--unit", default=GROUP3["unit"], help="source unit (default KG)")
    group.add_argument("--pricetype", default=GROUP3["pricetype"], help="price type (default Retail)")
    group.add_argument("--currency", default=GROUP3["currency"], help="currency (default ETB)")
    group.add_argument("--flag", default=GROUP3["priceflag"], help="single price flag (default actual)")
    group.add_argument("--from", dest="date_from", type=_date, default=_date(DEFAULT_FROM), help=f"first reporting month (default {DEFAULT_FROM})")
    group.add_argument("--to", dest="date_to", type=_date, default=_date(DEFAULT_TO), help=f"last reporting month (default {DEFAULT_TO})")


def _series_from_args(conn: psycopg.Connection, args: argparse.Namespace) -> reports.Series:
    return reports.resolve_series(conn, args.commodity_id, args.unit, args.pricetype, args.currency, args.flag)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_import(settings: Settings, args: argparse.Namespace) -> int:
    prices = Path(args.prices) if args.prices else None
    markets = Path(args.markets) if args.markets else None
    report = importer.run_import(settings.importer, prices_path=prices, markets_path=markets)
    print(report.summary())
    if report.rejections:
        print("\nRejected records:")
        for r in report.rejections:
            print(f"  {r.source_file} line {r.line_number}: {r.reason}")
    return 0


def cmd_history(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        market = reports.resolve_market(conn, args.market)
        series = _series_from_args(conn, args)
        rows = reports.price_history(conn, market["market_id"], series, args.date_from, args.date_to)
    print(f"Report 1 - Price history: {market['market']} | commodity_id={series.commodity_id} {series.unit} "
          f"{series.pricetype} {series.currency} {series.priceflag}")
    print(f"Range: {args.date_from.isoformat()} to {args.date_to.isoformat()} ({len(rows)} calendar months)")
    print(f"Price flags included: {series.priceflag}")
    print()
    headers = ["month", "market", "commodity", "unit", "pricetype", "currency", "priceflag", "price",
               "observation_count", "observation_ids", "case_status", "case_decision"]
    print(format_table(headers, rows))
    missing = sum(1 for r in rows if r["price"] is None)
    print(f"\nMonths without a qualifying observation: {missing} (shown as NULL, not zero)")
    return 0


def cmd_compare(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        market1 = reports.resolve_market(conn, args.market1)
        market2 = reports.resolve_market(conn, args.market2)
        series = _series_from_args(conn, args)
        result = reports.market_comparison(conn, market1["market_id"], market2["market_id"], series,
                                           args.date_from, args.date_to)
    print(f"Report 2 - Market comparison: {market1['market']} minus {market2['market']}")
    print(f"Range: {args.date_from.isoformat()} to {args.date_to.isoformat()} | "
          f"commodity_id={series.commodity_id} {series.unit} {series.pricetype} {series.currency} {series.priceflag}")
    print(f"Price flags included: {series.priceflag}")
    print()
    print("Matched months (a qualifying price at both markets):")
    print(format_table(
        ["month", "market1", "market2", "price_market1", "price_market2", "price_difference",
         "market1_observation_ids", "market2_observation_ids", "market1_case_status", "market2_case_status"],
        result["matched"],
    ))
    print()
    print("Excluded months (set operation EXCEPT: calendar months with no comparable pair):")
    print(format_table(["month", "market1_missing", "market2_missing", "reason"], result["excluded"]))
    print()
    print(f"Matched months: {result['matched_count']} | Excluded months: {result['excluded_count']} | "
          f"Calendar months in range: {result['total_months']}")
    if result["matched_count"] + result["excluded_count"] != result["total_months"]:  # pragma: no cover
        raise RuntimeError("Internal error: matched and excluded months do not add up")
    return 0


def cmd_changes(settings: Settings, args: argparse.Namespace) -> int:
    flags = args.flags or [args.flag]
    with db.connection(settings.analyst) as conn:
        market = reports.resolve_market(conn, args.market)
        series = _series_from_args(conn, args)
        rows = reports.price_changes(conn, market["market_id"], series, args.date_from, args.date_to,
                                     args.threshold, flags)
    print(f"Report 3 - Changes to review: {market['market']} | commodity_id={series.commodity_id} "
          f"{series.unit} {series.pricetype} {series.currency}")
    print(f"Range: {args.date_from.isoformat()} to {args.date_to.isoformat()} | threshold: {args.threshold}% month-over-month")
    print(f"Price flags included: {', '.join(flags)}")
    print("Rule: only consecutive calendar months are compared; a missing month breaks the comparison.")
    print()
    print(format_table(
        ["market", "priceflag", "previous_month", "current_month", "previous_price", "current_price",
         "price_change", "pct_change", "direction", "previous_observation_ids", "current_observation_ids"],
        rows,
    ))
    print(f"\nDetected changes: {len(rows)}")
    return 0


def cmd_coverage(settings: Settings, args: argparse.Namespace) -> int:
    flags = args.flags or [args.flag]
    with db.connection(settings.analyst) as conn:
        series = _series_from_args(conn, args)
        rows = reports.coverage(conn, args.area, series, args.date_from, args.date_to, flags)
    print(f"Report 4 - Coverage: area '{args.area}' | commodity_id={series.commodity_id} "
          f"{series.unit} {series.pricetype} {series.currency}")
    print(f"Range: {args.date_from.isoformat()} to {args.date_to.isoformat()} | price flags: {', '.join(flags)}")
    print()
    print(format_table(
        ["admin1", "market_id", "market", "priceflag", "qualifying_months", "qualifying_observations", "first_month", "last_month"],
        rows,
    ))
    print(f"\nMarkets in area: {len({r['market_id'] for r in rows})} | rows: {len(rows)} | "
          f"markets with zero qualifying months: {len({r['market_id'] for r in rows if r['qualifying_months'] == 0})}")
    return 0


def cmd_group3(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        rows = group3.monthly_availability(
            conn, year=args.year, commodity_id=args.commodity_id, unit=args.unit,
            pricetype=args.pricetype, currency=args.currency, priceflag=args.flag,
            market1=args.market1, market2=args.market2,
        )
        trace_rows = group3.trace(
            conn, year=args.year, commodity_id=args.commodity_id, unit=args.unit,
            pricetype=args.pricetype, currency=args.currency, priceflag=args.flag,
            market1=args.market1, market2=args.market2,
        ) if args.trace else []
    print(f"Group 3 - Monthly Rice Price Availability: {args.market1} vs {args.market2} ({args.year})")
    print(f"Series: commodity_id={args.commodity_id} {args.unit} {args.pricetype} {args.currency} "
          f"priceflag={args.flag} | price column as recorded | missing price = NULL (never zero)")
    print()
    print(group3.format_report(rows))
    print()
    print("Classification summary:")
    summary = group3.summarise(rows)
    for key in ("TOTAL_MONTHS", *group3.CLASSIFICATIONS, "MONTHS_WITH_MISSING_MARKET", "MONTHS_WITH_BOTH_PRICES", "MONTHS_WITH_NO_PRICE"):
        print(f"  {key}: {summary[key]}")
    print()
    print("Explanations:")
    print(group3.format_explanations(rows))
    if args.trace:
        print()
        print(f"Traceability - source observations behind the report ({len(trace_rows)} rows):")
        print(group3.format_trace(trace_rows))
    return 0


def cmd_open_case(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.reviewer) as conn:
        row = reviews.open_case(conn, args.observation_id, args.reason, args.priority, args.reviewer_name)
    if row["created"]:
        print(f"Review case {row['case_id']} created (priority {row['priority']}) on observation {row['observation_id']}.")
    else:
        print(f"Observation {row['observation_id']} already has OPEN case {row['case_id']} "
              f"(priority {row['priority']}, opened by {row['opened_by']}); no duplicate was created.")
    print(row["message"])
    return 0


def cmd_queue(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.reviewer) as conn:
        rows = reviews.open_queue(conn)
    print("Open review queue (high priority first, then oldest case first):")
    print(reviews.format_queue(rows))
    print(f"\nOpen cases: {len(rows)}")
    return 0


def cmd_resolve(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.reviewer) as conn:
        row = reviews.resolve_case(conn, args.case_id, args.decision, args.reason, args.reviewer_name)
    print(f"Review case {row['case_id']} resolved: decision='{row['decision']}', reviewer='{row['resolved_by']}', "
          f"resolved_at={row['resolved_at']}, audit_id={row['audit_id']}")
    return 0


def cmd_case_history(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        rows = reviews.review_history(conn, args.case_id)
    print("Review history (OPENED and RESOLVED events; audit ids from the database trigger):")
    print(reviews.format_history(rows))
    return 0


def cmd_markets(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        rows = reports.list_markets(conn, args.area)
    print(format_table(["market_id", "market", "admin1", "admin2"], rows))
    return 0


def cmd_series(settings: Settings, args: argparse.Namespace) -> int:
    with db.connection(settings.analyst) as conn:
        rows = reports.list_series(conn, args.commodity_id)
    print(format_table(["commodity_id", "commodity", "category", "unit", "pricetype", "currency", "priceflag", "observation_count"], rows))
    return 0


# ---------------------------------------------------------------------------
# Interactive menu
# ---------------------------------------------------------------------------
def _ask(prompt: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    value = input(f"{prompt}{suffix}: ").strip()
    return value if value else (default or "")


def _ask_date(prompt: str, default: str) -> date:
    while True:
        text = _ask(prompt, default)
        try:
            return date.fromisoformat(text)
        except ValueError:
            print("  Please enter a date as YYYY-MM-DD.")


def _ask_int(prompt: str, default: int | None = None) -> int:
    while True:
        text = _ask(prompt, str(default) if default is not None else None)
        try:
            return int(text)
        except ValueError:
            print("  Please enter a whole number.")


def _pick(conn: psycopg.Connection, title: str, rows: list[dict[str, Any]], label: Callable[[dict], str],
          default_id: str | None = None) -> dict[str, Any]:
    print(f"\n{title}")
    for i, row in enumerate(rows, start=1):
        print(f"  {i:3d}. {label(row)}")
    while True:
        text = _ask("Select a number (or type a value directly)", default_id)
        if text.isdigit() and 1 <= int(text) <= len(rows):
            return rows[int(text) - 1]
        matches = [r for r in rows if any(str(v) == text for v in r.values())]
        if len(matches) == 1:
            return matches[0]
        print("  Not a valid selection. Try again.")


def interactive(settings: Settings) -> int:
    menu = """
======== Ethiopian Market Price Monitor - Section A, Group 3 ========
 1. Import source data (importer role)
 2. Report 1 - Price history
 3. Report 2 - Market comparison
 4. Report 3 - Changes to review
 5. Report 4 - Coverage
 6. Group 3 - Monthly rice availability: Harar vs Diredawa
 7. Group 3 - Trace a month to its source observations
 8. Open a review case (reviewer role)
 9. View the review queue (reviewer role)
10. Resolve a review case (reviewer role)
11. View review history
12. List markets in an administrative area
13. List price series
 0. Exit
"""
    while True:
        print(menu)
        choice = _ask("Choose an option").strip()
        try:
            if choice == "0":
                print("Goodbye.")
                return 0
            if choice == "1":
                ns = argparse.Namespace(prices=None, markets=None)
                cmd_import(settings, ns)
            elif choice in {"2", "3", "4", "5", "7"}:
                with db.connection(settings.analyst) as conn:
                    if choice == "5":
                        areas = reports.list_admin_areas(conn)
                        print("\nAdministrative areas: " + ", ".join(areas))
                        area = _ask("Administrative area (for example Harari or Dire Dawa)", "Harari")
                        ns = argparse.Namespace(
                            area=area, commodity_id=_ask_int("commodity_id", GROUP3["commodity_id"]),
                            unit=_ask("unit", GROUP3["unit"]), pricetype=_ask("pricetype", GROUP3["pricetype"]),
                            currency=_ask("currency", GROUP3["currency"]), flag=_ask("single flag", GROUP3["priceflag"]),
                            flags=_flags(_ask("price flags, comma separated", GROUP3["priceflag"])),
                            date_from=_ask_date("from", DEFAULT_FROM), date_to=_ask_date("to", DEFAULT_TO),
                        )
                        cmd_coverage(settings, ns)
                    else:
                        market = _pick(conn, "Markets", reports.list_markets(conn),
                                       lambda m: f"{m['market']} (id {m['market_id']}, {m['admin1'] or 'no admin1'})",
                                       "Harar" if choice != "3" else "Harar")
                        series_rows = reports.list_series(conn, GROUP3["commodity_id"])
                        if choice == "7":
                            ns = argparse.Namespace(
                                year=_ask_int("Year", GROUP3["year"]), commodity_id=GROUP3["commodity_id"],
                                unit=GROUP3["unit"], pricetype=GROUP3["pricetype"], currency=GROUP3["currency"],
                                flag=GROUP3["priceflag"], market1=GROUP3["market1"], market2=GROUP3["market2"],
                                trace=True,
                            )
                            cmd_group3(settings, ns)
                            num = _ask_int("How many trace rows to show", 5)
                            from src.formatting import format_table as _ft
                            ns_market = market
                            rows = group3.trace(conn, year=ns.year)
                            month_rows = [r for r in rows if r["month"] and str(r["month"])[:7] == _ask("Month (YYYY-MM)", "2025-07")]
                            print(_ft(["month", "market", "observation_id", "obs_date", "price", "priceflag", "record_origin", "case_id", "case_status", "case_decision"], month_rows[:num]))
                            continue
                        if choice == "3":
                            other = _pick(conn, "Second market", reports.list_markets(conn),
                                          lambda m: f"{m['market']} (id {m['market_id']}, {m['admin1'] or 'no admin1'})", "Diredawa")
                            ns = argparse.Namespace(
                                market1=str(market["market_id"]), market2=str(other["market_id"]),
                                commodity_id=_ask_int("commodity_id", GROUP3["commodity_id"]),
                                unit=_ask("unit", GROUP3["unit"]), pricetype=_ask("pricetype", GROUP3["pricetype"]),
                                currency=_ask("currency", GROUP3["currency"]), flag=_ask("flag", GROUP3["priceflag"]),
                                date_from=_ask_date("from", DEFAULT_FROM), date_to=_ask_date("to", DEFAULT_TO),
                            )
                            cmd_compare(settings, ns)
                        elif choice == "4":
                            ns = argparse.Namespace(
                                market=str(market["market_id"]), commodity_id=_ask_int("commodity_id", GROUP3["commodity_id"]),
                                unit=_ask("unit", GROUP3["unit"]), pricetype=_ask("pricetype", GROUP3["pricetype"]),
                                currency=_ask("currency", GROUP3["currency"]), flag=_ask("series flag", GROUP3["priceflag"]),
                                flags=None, threshold=_decimal(_ask("threshold % (month-over-month)", "10")),
                                date_from=_ask_date("from", DEFAULT_FROM), date_to=_ask_date("to", DEFAULT_TO),
                            )
                            cmd_changes(settings, ns)
                        else:
                            ns = argparse.Namespace(
                                market=str(market["market_id"]), commodity_id=_ask_int("commodity_id", GROUP3["commodity_id"]),
                                unit=_ask("unit", GROUP3["unit"]), pricetype=_ask("pricetype", GROUP3["pricetype"]),
                                currency=_ask("currency", GROUP3["currency"]), flag=_ask("flag", GROUP3["priceflag"]),
                                date_from=_ask_date("from", DEFAULT_FROM), date_to=_ask_date("to", DEFAULT_TO),
                            )
                            cmd_history(settings, ns)
            elif choice == "6":
                ns = argparse.Namespace(
                    year=_ask_int("Year", GROUP3["year"]), commodity_id=GROUP3["commodity_id"],
                    unit=GROUP3["unit"], pricetype=GROUP3["pricetype"], currency=GROUP3["currency"],
                    flag=GROUP3["priceflag"], market1=GROUP3["market1"], market2=GROUP3["market2"],
                    trace=_ask("Show source observation trace too? (y/n)", "n").lower().startswith("y"),
                )
                cmd_group3(settings, ns)
            elif choice == "8":
                ns = argparse.Namespace(
                    observation_id=_ask_int("Source observation_id"),
                    reason=_ask("Reason for opening the case"),
                    priority=_ask("Priority (high/normal)", "normal"),
                    reviewer_name=_ask("Reviewer name", "reviewer_demo"),
                )
                cmd_open_case(settings, ns)
            elif choice == "9":
                cmd_queue(settings, argparse.Namespace())
            elif choice == "10":
                ns = argparse.Namespace(
                    case_id=_ask_int("Case id"),
                    decision=_ask("Decision (Keep / Follow up / Insufficient evidence)"),
                    reason=_ask("Resolution reason"),
                    reviewer_name=_ask("Reviewer name", "reviewer_demo"),
                )
                cmd_resolve(settings, ns)
            elif choice == "11":
                text = _ask("Case id (blank = all cases)", "")
                cmd_case_history(settings, argparse.Namespace(case_id=int(text) if text else None))
            elif choice == "12":
                with db.connection(settings.analyst) as conn:
                    print("\nAdministrative areas: " + ", ".join(reports.list_admin_areas(conn)))
                cmd_markets(settings, argparse.Namespace(area=_ask("Area (blank = all)", "") or None))
            elif choice == "13":
                cmd_series(settings, argparse.Namespace(commodity_id=None))
            else:
                print("Unknown option. Enter a number from the menu.")
        except KeyboardInterrupt:
            print("\nCancelled.")
        except psycopg.OperationalError as exc:
            print(f"\nDatabase connection failed: {exc}\nCheck PostgreSQL is running and the .env settings are correct.")
        except psycopg.Error as exc:
            print(f"\nDatabase error: {exc.diag.message_primary or exc}")
        except (reports.ReportInputError, reviews.ReviewInputError, ValueError) as exc:
            print(f"\nInput error: {exc}")


# ---------------------------------------------------------------------------
# Parser and main
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="Ethiopian Market Price Monitor - CS2030 Fall 2026, Section A, Group 3 (Rice, 1 KG, Harar vs Diredawa, 2025)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", help="Import the WFP CSV snapshot (importer role)")
    p.add_argument("--prices", help="price CSV (default data/wfp_food_prices_eth.csv)")
    p.add_argument("--markets", help="market CSV (default data/wfp_markets_eth.csv)")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("history", help="Report 1 - Price history")
    p.add_argument("--market", default=GROUP3["market1"], help="market name or market_id (default Harar)")
    _add_series_args(p)
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("compare", help="Report 2 - Market comparison")
    p.add_argument("--market1", default=GROUP3["market1"], help="first market name or id")
    p.add_argument("--market2", default=GROUP3["market2"], help="second market name or id")
    _add_series_args(p)
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("changes", help="Report 3 - Changes to review (LAG window function)")
    p.add_argument("--market", default=GROUP3["market1"], help="market name or market_id")
    p.add_argument("--threshold", type=_decimal, default=reports.DEFAULT_THRESHOLD_PCT, help="large-change threshold in percent (default 10)")
    p.add_argument("--flags", type=_flags, default=None, help="comma-separated price flags (default: the series flag)")
    _add_series_args(p)
    p.set_defaults(func=cmd_changes)

    p = sub.add_parser("coverage", help="Report 4 - Coverage by administrative area")
    p.add_argument("--area", required=True, help="administrative area (admin1), e.g. Harari")
    p.add_argument("--flags", type=_flags, default=None, help="comma-separated price flags (default: the series flag)")
    _add_series_args(p)
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser("group3", help="Group 3 - Monthly Rice Price Availability: Harar vs Diredawa")
    p.add_argument("--year", type=int, default=GROUP3["year"])
    p.add_argument("--commodity-id", type=int, default=GROUP3["commodity_id"])
    p.add_argument("--unit", default=GROUP3["unit"])
    p.add_argument("--pricetype", default=GROUP3["pricetype"])
    p.add_argument("--currency", default=GROUP3["currency"])
    p.add_argument("--flag", default=GROUP3["priceflag"])
    p.add_argument("--market1", default=GROUP3["market1"])
    p.add_argument("--market2", default=GROUP3["market2"])
    p.add_argument("--trace", action="store_true", help="also list the source observations behind the report")
    p.set_defaults(func=cmd_group3)

    p = sub.add_parser("open-case", help="Open a review case (reviewer role)")
    p.add_argument("--observation-id", type=int, required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--priority", choices=reviews.PRIORITIES, default="normal")
    p.add_argument("--reviewer", dest="reviewer_name", default="reviewer")
    p.set_defaults(func=cmd_open_case)

    p = sub.add_parser("queue", help="View the open review queue (reviewer role)")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("resolve", help="Resolve a review case (reviewer role)")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--decision", choices=reviews.DECISIONS, required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--reviewer", dest="reviewer_name", default="reviewer")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("case-history", help="View review history (analyst role)")
    p.add_argument("--case-id", type=int, default=None)
    p.set_defaults(func=cmd_case_history)

    p = sub.add_parser("markets", help="List markets")
    p.add_argument("--area", default=None)
    p.set_defaults(func=cmd_markets)

    p = sub.add_parser("series", help="List price series")
    p.add_argument("--commodity-id", type=int, default=None)
    p.set_defaults(func=cmd_series)

    p = sub.add_parser("interactive", help="Interactive menu")
    p.set_defaults(func=lambda settings, args: interactive(settings))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()
    try:
        return args.func(settings, args)
    except psycopg.OperationalError as exc:
        print(f"Database connection failed: {exc}")
        print("Check that PostgreSQL is running and that the .env settings (host, port, user, password) are correct.", file=sys.stderr)
        return 1
    except psycopg.Error as exc:
        print(f"Database error: {exc.diag.message_primary or exc}", file=sys.stderr)
        return 1
    except (reports.ReportInputError, reviews.ReviewInputError, ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
