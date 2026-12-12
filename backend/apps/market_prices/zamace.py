"""Import ZAMACE's public ZMW observations without making farmer requests wait on it."""
import logging
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import UUID

import requests
from django.db import transaction
from django.utils import timezone

from .models import ZamaceQuote

logger = logging.getLogger(__name__)
BASE = "https://api.zamace.co.zm/api/v1/website/markets/public_retrieve_zmw_"
SPOT = BASE + "spot_market_prices"
HISTORY = BASE + "historical_spot_market_prices"


def _text(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError("Invalid quote field")
    return value.strip()


def _positive(value):
    number = Decimal(str(value))
    if not number.is_finite() or not 0 < number < 10**10 or number.quantize(Decimal("0.0001")) != number:
        raise ValueError("Invalid price or quantity")
    return number


def _parse(row):
    if (not isinstance(row, dict) or row.get("publicly_visible") is not True
            or _text(row["currency"], 3).lower() != "zmw"
            or _text(row["unit_measure"], 32).lower() != "metric tonnes"):
        raise ValueError("Unsupported quote")
    observed = date.fromisoformat(row["date"])
    if observed > timezone.localdate():
        raise ValueError("Future observation")
    return UUID(str(row["id"])), {
        "commodity": _text(row["commodity"], 100).lower(),
        "location": _text(row["location"], 100),
        "grade": _text(row["quality_grade"], 32),
        "observed_on": observed,
        "zmw_per_tonne": _positive(row["price"]),
        "quantity_tonnes": _positive(row["quantity"]),
    }


def _fetch(url):
    response = requests.get(url, timeout=(5, 15))
    response.raise_for_status()
    rows = response.json(parse_float=Decimal)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or invalid ZAMACE response")
    quotes = {}
    for row in rows:
        try:
            key, fields = _parse(row)
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
        quotes[key] = fields
    if not quotes:
        raise ValueError("No usable ZAMACE observations")
    if len(quotes) < len(rows):
        logger.warning("Skipped %d invalid or duplicate ZAMACE rows", len(rows) - len(quotes))
    return quotes


def sync_zamace():
    spot = _fetch(SPOT)
    try:
        historical = _fetch(HISTORY)
    except (requests.RequestException, ValueError):
        logger.warning("ZAMACE history unavailable, importing spot only")
        historical = {}

    with transaction.atomic():
        ZamaceQuote.objects.filter(in_spot_feed=True).exclude(pk__in=spot).update(in_spot_feed=False)
        for key, fields in {**historical, **spot}.items():
            ZamaceQuote.objects.update_or_create(
                pk=key, defaults={**fields, "in_spot_feed": key in spot}
            )
    return {"spot": len(spot), "history": len(historical.keys() - spot.keys())}


def spot_cards():
    """Show the latest observation per series, with its original date and units."""
    cards = []
    seen = set()
    cutoff = timezone.localdate() - timedelta(days=7)
    for quote in ZamaceQuote.objects.filter(in_spot_feed=True):
        series = (quote.commodity, quote.location, quote.grade)
        if series in seen:
            continue
        seen.add(series)
        cards.append({
            "source": "ZAMACE",
            "commodity": quote.commodity.replace("_", " ").title(),
            "region": quote.location,
            "grade": quote.grade,
            "observed_on": quote.observed_on.isoformat(),
            "stale": quote.observed_on < cutoff,
            "zmw_per_tonne": str(quote.zmw_per_tonne),
            "zmw_per_50kg": str((quote.zmw_per_tonne / 20).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        })
    return cards
