"""PricePulse services for scraping, comparison, and alerting."""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import requests
from bs4 import BeautifulSoup
from decouple import config
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.farmers.models import Farmer

from .local import comparable_value, WEIGHT_TO_BAG
from .models import MarketPrice, PriceAlert

logger = logging.getLogger(__name__)

ZNFU_MARKET_PRICES_URL = config("ZNFU_MARKET_PRICES_URL", default="https://www.znfu.org.zm/market-prices")
ZNFU_MARKET_TIMEOUT_SECONDS = config("ZNFU_MARKET_TIMEOUT_SECONDS", cast=int, default=10)
PRICE_DECIMAL_PLACES = Decimal("0.01")
PERCENT_DECIMAL_PLACES = Decimal("0.01")


def _normalize_commodity(value: str) -> str | None:
    normalized = re.sub(r"[^A-Z0-9]+", "_", (value or "").upper()).strip("_")
    aliases = {
        "BEANS": MarketPrice.Commodity.BEANS,
        "MAIZE": MarketPrice.Commodity.MAIZE,
        "GROUNDNUT": MarketPrice.Commodity.GROUNDNUTS,
        "GROUNDNUTS": MarketPrice.Commodity.GROUNDNUTS,
        "CASSAVA": MarketPrice.Commodity.CASSAVA,
        "SOYA": MarketPrice.Commodity.SOYA_BEANS,
        "SOYABEANS": MarketPrice.Commodity.SOYA_BEANS,
        "SOYA_BEANS": MarketPrice.Commodity.SOYA_BEANS,
        "SOY_BEANS": MarketPrice.Commodity.SOYA_BEANS,
        "SUNFLOWER": MarketPrice.Commodity.SUNFLOWER,
        "WHEAT": MarketPrice.Commodity.WHEAT,
    }
    return aliases.get(normalized)


def _season_from_date(value: date) -> str:
    if value.month >= 10:
        return f"{value.year}/{str(value.year + 1)[-2:]}"
    return f"{value.year - 1}/{str(value.year)[-2:]}"


def current_season(today: date | None = None) -> str:
    return _season_from_date(today or timezone.localdate())


def _to_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value.quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP)
    cleaned = re.sub(r"[^0-9.,-]", "", str(value or ""))
    if not cleaned:
        raise InvalidOperation("Empty decimal value")
    if cleaned.count(",") == 1 and cleaned.count(".") == 0:
        cleaned = cleaned.replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "")
    return Decimal(cleaned).quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP)


def _deviation_pct(znfu_price: Decimal, reference_price: Decimal) -> Decimal:
    if reference_price == Decimal("0.00"):
        return Decimal("0.00")
    deviation = ((znfu_price - reference_price) / reference_price) * Decimal("100")
    return deviation.quantize(PERCENT_DECIMAL_PLACES, rounding=ROUND_HALF_UP)


def sync_historical_reference_price(
    commodity: str,
    *,
    season: str,
    unit: str = MarketPrice.Unit.BAG_50KG,
    latest_price_id: str | None = None,
) -> MarketPrice | None:
    normalized = _normalize_commodity(commodity)
    if normalized is None:
        return None

    historical_window = MarketPrice.objects.filter(unit=unit,
        commodity=normalized,
        source=MarketPrice.Source.ZNFU_MARKET,
    )
    if latest_price_id is not None:
        historical_window = historical_window.exclude(id=latest_price_id)

    historical_prices = list(historical_window.order_by("-recorded_at")[:3])
    if not historical_prices:
        return None

    total = sum((Decimal(record.price_zmw) for record in historical_prices), Decimal("0.00"))
    average_price = (total / Decimal(len(historical_prices))).quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    MarketPrice.objects.filter(
        commodity=normalized,
        source=MarketPrice.Source.PLATFORM_HISTORICAL, unit=unit,
        province="",
        is_active=True,
    ).update(is_active=False)

    return MarketPrice.objects.create(
        commodity=normalized,
        source=MarketPrice.Source.PLATFORM_HISTORICAL,
        price_zmw=average_price,
        unit=unit,
        province="",
        season=season,
        is_active=True,
    )


class ZNFUScraperService:
    """Scrape the latest ZNFU open-market prices from the public website."""

    @staticmethod
    def _extract_table_rows(html: str) -> list[dict[str, Any]]:
        soup = BeautifulSoup(html, "html.parser")
        extracted: list[dict[str, Any]] = []

        for table in soup.find_all("table"):
            header_cells = [cell.get_text(" ", strip=True).lower() for cell in table.find_all("th")]
            commodity_index = next((idx for idx, value in enumerate(header_cells) if "commodity" in value or "crop" in value), 0)
            price_index = next((idx for idx, value in enumerate(header_cells) if "price" in value), 1)

            for row in table.find_all("tr"):
                cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
                if len(cells) <= max(commodity_index, price_index):
                    continue

                commodity = _normalize_commodity(cells[commodity_index])
                if commodity is None:
                    continue

                try:
                    price_zmw = _to_decimal(cells[price_index])
                except (InvalidOperation, ValueError):
                    continue

                extracted.append(
                    {
                        "commodity": commodity,
                        "price_zmw": price_zmw,
                        "unit": MarketPrice.Unit.BAG_50KG,
                        "source": MarketPrice.Source.ZNFU_MARKET,
                    }
                )

            if extracted:
                break

        return extracted

    @classmethod
    def fetch_latest_prices(cls) -> list[dict[str, Any]]:
        try:
            response = requests.get(ZNFU_MARKET_PRICES_URL, timeout=ZNFU_MARKET_TIMEOUT_SECONDS)
            response.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("PricePulse ZNFU refresh failed: %s", exc)
            return []

        try:
            return cls._extract_table_rows(response.text)
        except Exception as exc:  # pragma: no cover - defensive non-critical path
            logger.warning("PricePulse ZNFU HTML parsing failed: %s", exc)
            return []


class PriceAlertService:
    """Price deviation alerts and farmer-facing comparison payloads."""

    ABOVE_THRESHOLD = Decimal("15.00")
    BELOW_THRESHOLD = Decimal("-10.00")

    @staticmethod
    def _latest_price(commodity: str, source: str) -> MarketPrice | None:
        normalized = _normalize_commodity(commodity) or commodity
        return (
            MarketPrice.objects.filter(
                commodity=normalized,
                source=source, unit__in=WEIGHT_TO_BAG,
                is_active=True,
            )
            .order_by("-recorded_at")
            .first()
        )

    @staticmethod
    def _commodity_farmer_filter(commodity: str) -> Q:
        normalized = _normalize_commodity(commodity) or commodity
        display = dict(MarketPrice.Commodity.choices).get(normalized, normalized.replace("_", " ").title())
        candidates = {
            normalized,
            normalized.lower(),
            normalized.replace("_", " "),
            display,
            display.lower(),
        }
        query = Q()
        for candidate in candidates:
            query |= Q(primary_crop__iexact=candidate)
        return query

    @staticmethod
    def _historical_average(commodity: str) -> Decimal:
        normalized = _normalize_commodity(commodity) or commodity
        historical_prices = list(
            MarketPrice.objects.filter(
                commodity=normalized,
                source=MarketPrice.Source.PLATFORM_HISTORICAL, unit__in=WEIGHT_TO_BAG,
            ).order_by("-recorded_at")[:3]
        )

        if not historical_prices:
            return Decimal("0.00")

        total = sum((comparable_value(record) for record in historical_prices), Decimal("0.00"))
        return (total / Decimal(len(historical_prices))).quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP)

    @classmethod
    def check_and_send_alerts(cls, commodity: str) -> int:
        normalized = _normalize_commodity(commodity)
        if normalized is None:
            logger.info("PricePulse alert check skipped for unsupported commodity: %s", commodity)
            return 0

        znfu_price = cls._latest_price(normalized, MarketPrice.Source.ZNFU_MARKET)
        reference_price = cls._latest_price(normalized, MarketPrice.Source.REFERENCE)
        if znfu_price is None or reference_price is None:
            logger.info("PricePulse alert check skipped for %s due to missing ZNFU or reference prices", normalized)
            return 0

        deviation_pct = _deviation_pct(comparable_value(znfu_price), comparable_value(reference_price))
        if not (deviation_pct > cls.ABOVE_THRESHOLD or deviation_pct < cls.BELOW_THRESHOLD):
            return 0

        alert_type = (
            PriceAlert.AlertType.ABOVE_THRESHOLD
            if deviation_pct > cls.ABOVE_THRESHOLD
            else PriceAlert.AlertType.BELOW_THRESHOLD
        )
        farmers = Farmer.objects.filter(cls._commodity_farmer_filter(normalized)).select_related("user")
        dedupe_window_start = timezone.now() - timedelta(hours=24)

        from .tasks import send_farmer_price_alert, send_policy_risk_alert

        alerts_sent = 0
        for farmer in farmers.iterator():
            if PriceAlert.objects.filter(
                farmer=farmer,
                commodity=normalized,
                alert_type=alert_type,
                triggered_at__gte=dedupe_window_start,
            ).exists():
                continue

            alert = PriceAlert.objects.create(
                farmer=farmer,
                commodity=normalized,
                alert_type=alert_type,
                threshold_pct=abs(deviation_pct),
            )
            alerts_sent += 1

            def _enqueue_farmer_alert(alert_id: str = str(alert.id)) -> None:
                try:
                    send_farmer_price_alert.delay(alert_id)
                except Exception:
                    logger.warning("PricePulse farmer alert queue failed for %s", alert_id)

            transaction.on_commit(_enqueue_farmer_alert)

        if deviation_pct < cls.BELOW_THRESHOLD:
            def _enqueue_policy_risk() -> None:
                try:
                    send_policy_risk_alert.delay(
                        normalized,
                        str(deviation_pct),
                        str(comparable_value(znfu_price)),
                        str(comparable_value(reference_price)),
                    )
                except Exception:
                    logger.warning("PricePulse policy risk queue failed for %s", normalized)

            transaction.on_commit(_enqueue_policy_risk)

        return alerts_sent

    @classmethod
    def get_price_comparison(cls, commodity: str) -> dict[str, Any]:
        normalized = _normalize_commodity(commodity)
        if normalized is None:
            return {
                "commodity": commodity,
                "date": timezone.localdate().isoformat(),
                "reference_price": Decimal("0.00"),
                "znfu_open_market": Decimal("0.00"),
                "comesa_regional": Decimal("0.00"),
                "platform_historical": Decimal("0.00"),
                "market_vs_reference_pct": 0.0,
                "recommendation": "NEUTRAL",
            }

        reference_price = cls._latest_price(normalized, MarketPrice.Source.REFERENCE)
        znfu_price = cls._latest_price(normalized, MarketPrice.Source.ZNFU_MARKET)
        comesa_price = cls._latest_price(normalized, MarketPrice.Source.COMESA_REGIONAL)
        historical_average = cls._historical_average(normalized)

        reference_value = comparable_value(reference_price) if reference_price else Decimal("0.00")
        znfu_value = comparable_value(znfu_price) if znfu_price else Decimal("0.00")
        comesa_value = comparable_value(comesa_price) if comesa_price else Decimal("0.00")
        comparison_date = max(
            [
                record.recorded_at.date()
                for record in [reference_price, znfu_price, comesa_price]
                if record is not None
            ]
            or [timezone.localdate()]
        )

        pct_difference = _deviation_pct(znfu_value, reference_value)
        if not znfu_price or not reference_price:
            recommendation = "NEUTRAL"
        elif reference_value > Decimal("0.00") and znfu_value <= (reference_value * Decimal("1.05")):
            recommendation = "SELL_NOW"
        elif reference_value > Decimal("0.00") and znfu_value > (reference_value * Decimal("1.15")):
            recommendation = "HOLD"
        else:
            recommendation = "NEUTRAL"

        return {
            "commodity": normalized,
            "date": comparison_date.isoformat(),
            "reference_price": reference_value.quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP),
            "znfu_open_market": znfu_value.quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP),
            "comesa_regional": comesa_value.quantize(PRICE_DECIMAL_PLACES, rounding=ROUND_HALF_UP),
            "platform_historical": historical_average,
            "market_vs_reference_pct": float(pct_difference),
            "recommendation": recommendation,
        }
