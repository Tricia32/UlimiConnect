"""Celery tasks for PricePulse market prices."""
from __future__ import annotations

import logging
from decimal import Decimal

from celery import shared_task

from apps.authentication.models import User
from apps.notifications.services import EmailService, SMSService

from .models import MarketPrice, PriceAlert
from .services import PriceAlertService, ZNFUScraperService, current_season, sync_historical_reference_price

logger = logging.getLogger(__name__)


@shared_task(name="market_prices.send_farmer_price_alert")
def send_farmer_price_alert(alert_id: str) -> None:
    try:
        alert = PriceAlert.objects.select_related("farmer").get(id=alert_id)
    except PriceAlert.DoesNotExist:
        logger.warning("PricePulse alert %s no longer exists", alert_id)
        return

    farmer = alert.farmer
    direction = "above" if alert.alert_type == PriceAlert.AlertType.ABOVE_THRESHOLD else "below"
    message = (
        f"PricePulse: {alert.get_commodity_display()} market prices are now {direction} the reference price by "
        f"{alert.threshold_pct}%. Review whether to sell now or hold produce."
    )
    try:
        if farmer.phone_number:
            SMSService().send(phone_number=farmer.phone_number, message=message)
            alert.message_sent = True
            alert.save(update_fields=["message_sent"])
    except Exception as exc:  # pragma: no cover - notification backend dependent
        logger.warning("PricePulse farmer notification failed for %s: %s", alert_id, exc)


@shared_task(name="market_prices.send_policy_risk_alert")
def send_policy_risk_alert(commodity: str, deviation_pct: str, znfu_price: str, reference_price: str) -> None:
    subject = f"PricePulse policy risk: {commodity.replace('_', ' ').title()} below the reference price"
    body = (
        f"ZNFU market price for {commodity.replace('_', ' ').title()} is {znfu_price} ZMW versus "
        f"the reference price {reference_price} ZMW. Deviation: {deviation_pct}%. Immediate district review recommended."
    )

    try:
        if hasattr(EmailService, "send_to_role"):
            EmailService().send_to_role(role="moderator", subject=subject, body=body)
            return
    except Exception as exc:  # pragma: no cover - notification backend dependent
        logger.warning("PricePulse role email dispatch failed: %s", exc)

    for manager in User.objects.filter(role="moderator", is_active=True).exclude(email=""):
        try:
            EmailService().send(manager.email, subject, body)
        except Exception as exc:  # pragma: no cover - notification backend dependent
            logger.warning("PricePulse Marketing Assistant email failed for %s: %s", manager.email, exc)


@shared_task(name="market_prices.refresh_market_prices")
def refresh_market_prices() -> str:
    prices = ZNFUScraperService.fetch_latest_prices()
    refreshed_count = 0
    triggered_alerts = 0
    season = current_season()

    for price in prices:
        MarketPrice.objects.filter(
            commodity=price["commodity"],
            source=MarketPrice.Source.ZNFU_MARKET,
            province="",
            is_active=True,
        ).update(is_active=False)
        latest_record = MarketPrice.objects.create(
            commodity=price["commodity"],
            source=MarketPrice.Source.ZNFU_MARKET,
            price_zmw=Decimal(price["price_zmw"]),
            unit=price.get("unit", MarketPrice.Unit.BAG_50KG),
            province="",
            season=season,
            is_active=True,
        )
        sync_historical_reference_price(
            price["commodity"],
            season=season,
            unit=price.get("unit", MarketPrice.Unit.BAG_50KG),
            latest_price_id=str(latest_record.id),
        )
        refreshed_count += 1

    for commodity, _ in MarketPrice.Commodity.choices:
        triggered_alerts += PriceAlertService.check_and_send_alerts(commodity)

    logger.info("PricePulse: refreshed %s prices, triggered %s alerts", refreshed_count, triggered_alerts)
    return f"PricePulse: refreshed {refreshed_count} prices, triggered {triggered_alerts} alerts"


@shared_task(name="market_prices.refresh_zamace")
def refresh_zamace():
    from .zamace import sync_zamace

    return sync_zamace()
