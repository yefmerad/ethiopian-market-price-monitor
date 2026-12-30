"""Row validation and source-key helpers for the CSV import.

Every validation problem raises RowRejected with a readable reason. The
importer records the reason and the original record; it never inserts a
rejected record and never changes an accepted one.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import Decimal, InvalidOperation

REQUIRED_OBSERVATION_FIELDS = (
    "date", "market", "market_id", "category", "commodity", "commodity_id",
    "unit", "priceflag", "pricetype", "currency", "price",
)
REQUIRED_MARKET_FIELDS = ("market_id", "market", "countryiso3")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO3_RE = re.compile(r"^[A-Z]{3}$")
_PRICE_MAX = Decimal("9999999999.99")     # NUMERIC(12,2)
_USD_MAX = Decimal("99999999.9999")       # NUMERIC(12,4)


class RowRejected(ValueError):
    """Raised when a CSV row fails validation. The message is the reason."""


def _text(row: dict, field: str) -> str:
    value = row.get(field)
    return "" if value is None else str(value).strip()


def _parse_date(value: str, field: str) -> date:
    if not _DATE_RE.match(value):
        raise RowRejected(f"invalid {field} '{value}' (expected YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise RowRejected(f"invalid {field} '{value}' ({exc})") from exc


def _parse_decimal(value: str, field: str, *, maximum: Decimal, max_places: int) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise RowRejected(f"{field} '{value}' is not a number") from exc
    if not number.is_finite():
        raise RowRejected(f"{field} '{value}' is not a finite number")
    if number <= 0:
        raise RowRejected(f"{field} '{value}' must be greater than zero")
    if number > maximum:
        raise RowRejected(f"{field} '{value}' is too large for the column")
    exponent = number.as_tuple().exponent
    if isinstance(exponent, int) and -exponent > max_places:
        raise RowRejected(f"{field} '{value}' has more than {max_places} decimal places")
    return number


def validate_market_row(row: dict) -> dict:
    """Validate one row of the WFP market directory. Blank optional fields become None."""
    for field in REQUIRED_MARKET_FIELDS:
        if not _text(row, field):
            raise RowRejected(f"required field '{field}' is blank")

    try:
        market_id = int(_text(row, "market_id"))
    except ValueError as exc:
        raise RowRejected(f"market_id '{_text(row, 'market_id')}' is not an integer") from exc
    if market_id <= 0:
        raise RowRejected(f"market_id {market_id} must be positive")

    countryiso3 = _text(row, "countryiso3")
    if not _ISO3_RE.match(countryiso3):
        raise RowRejected(f"countryiso3 '{countryiso3}' must be three uppercase letters")

    def optional_coord(field: str, limit: int) -> Decimal | None:
        raw = _text(row, field)
        if raw == "":
            return None
        try:
            number = Decimal(raw)
        except InvalidOperation as exc:
            raise RowRejected(f"{field} '{raw}' is not a number") from exc
        if not number.is_finite() or number < -limit or number > limit:
            raise RowRejected(f"{field} '{raw}' is outside the range -{limit}..{limit}")
        return number

    return {
        "market_id": market_id,
        "market": _text(row, "market"),
        "countryiso3": countryiso3,
        "admin1": _text(row, "admin1") or None,
        "admin2": _text(row, "admin2") or None,
        "latitude": optional_coord("latitude", 90),
        "longitude": optional_coord("longitude", 180),
    }


def observation_source_key(obs_date: date, market_id: int, commodity_id: int, unit: str,
                           priceflag: str, pricetype: str, currency: str) -> str:
    """Deterministic key of one WFP observation (the CSV has no observation ID).

    The natural key of a WFP price row is date + market + commodity + unit +
    price flag + price type + currency. A SHA-256 digest of that tuple gives a
    stable, collision-free identity used for duplicate prevention.
    """
    raw = "|".join([
        obs_date.isoformat(), str(market_id), str(commodity_id), unit,
        priceflag, pricetype, currency,
    ])
    return "wfp:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_source_key(obs_date: date, market_id: int, commodity_id: int = 52, unit: str = "KG",
                    pricetype: str = "Retail", currency: str = "ETB", priceflag: str = "actual") -> str:
    """Key for a synthetic test record. The 'TEST:' prefix marks it as non-WFP."""
    return f"TEST:{obs_date.isoformat()}:{market_id}:{commodity_id}:{unit}:{pricetype}:{currency}:{priceflag}"


def validate_observation_row(row: dict, known_markets: dict[int, str]) -> dict:
    """Validate one row of the WFP food price file against the market directory."""
    for field in REQUIRED_OBSERVATION_FIELDS:
        if not _text(row, field):
            raise RowRejected(f"required field '{field}' is blank")

    obs_date = _parse_date(_text(row, "date"), "date")

    try:
        market_id = int(_text(row, "market_id"))
    except ValueError as exc:
        raise RowRejected(f"market_id '{_text(row, 'market_id')}' is not an integer") from exc
    try:
        commodity_id = int(_text(row, "commodity_id"))
    except ValueError as exc:
        raise RowRejected(f"commodity_id '{_text(row, 'commodity_id')}' is not an integer") from exc
    if market_id <= 0:
        raise RowRejected(f"market_id {market_id} must be positive")
    if commodity_id <= 0:
        raise RowRejected(f"commodity_id {commodity_id} must be positive")

    market = _text(row, "market")
    if market_id not in known_markets:
        raise RowRejected(f"market_id {market_id} ('{market}') is not in the market directory")
    if known_markets[market_id] != market:
        raise RowRejected(
            f"market name '{market}' does not match the market directory name "
            f"'{known_markets[market_id]}' for market_id {market_id}"
        )

    currency = _text(row, "currency")
    if not _ISO3_RE.match(currency):
        raise RowRejected(f"currency '{currency}' must be three uppercase letters")

    price = _parse_decimal(_text(row, "price"), "price", maximum=_PRICE_MAX, max_places=2)

    usd_raw = _text(row, "usdprice")
    usdprice = None
    if usd_raw != "":
        usdprice = _parse_decimal(usd_raw, "usdprice", maximum=_USD_MAX, max_places=4)

    unit = _text(row, "unit")
    priceflag = _text(row, "priceflag")
    pricetype = _text(row, "pricetype")

    return {
        "obs_date": obs_date,
        "market_id": market_id,
        "market": market,
        "commodity_id": commodity_id,
        "commodity": _text(row, "commodity"),
        "category": _text(row, "category"),
        "unit": unit,
        "priceflag": priceflag,
        "pricetype": pricetype,
        "currency": currency,
        "price": price,
        "usdprice": usdprice,
        "source_key": observation_source_key(
            obs_date, market_id, commodity_id, unit, priceflag, pricetype, currency
        ),
    }
