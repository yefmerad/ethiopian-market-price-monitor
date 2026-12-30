"""Small plain-text table formatter used by the CLI and the evidence scripts."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Sequence


def format_value(value: Any, null_text: str = "NULL") -> str:
    """Format one cell. None is always shown as NULL, never as zero."""
    if value is None:
        return null_text
    if isinstance(value, bool):
        return "YES" if value else "NO"
    if isinstance(value, Decimal):
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(str(v) for v in value) + "}"
    return str(value)


def format_table(headers: Sequence[str], rows: Iterable[Sequence[Any] | dict], null_text: str = "NULL") -> str:
    """Render rows (dicts or sequences) as a fixed-width text table."""
    table: list[list[str]] = []
    for row in rows:
        if isinstance(row, dict):
            table.append([format_value(row.get(h), null_text) for h in headers])
        else:
            table.append([format_value(v, null_text) for v in row])
    widths = [len(h) for h in headers]
    for line in table:
        for i, cell in enumerate(line):
            widths[i] = max(widths[i], len(cell))
    def fmt(cells: Sequence[str]) -> str:
        return " | ".join(c.ljust(widths[i]) for i, c in enumerate(cells))
    out = [fmt([str(h) for h in headers]), "-+-".join("-" * w for w in widths)]
    out.extend(fmt(line) for line in table)
    if not table:
        out.append("(no rows)")
    return "\n".join(out)
