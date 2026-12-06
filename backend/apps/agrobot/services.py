"""AgroBot services — WhatsApp and USSD webhook handling."""
from __future__ import annotations

from decimal import Decimal
import logging
from typing import Optional

import requests
from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

logger = logging.getLogger(__name__)


class USSDSessionService:
    """Redis-backed, short-lived USSD session state."""

    PREFIX = "agrobot:ussd:session"
    TTL_SECONDS = 300

    @classmethod
    def _cache_key(cls, session_id: str) -> str:
        return f"{cls.PREFIX}:{session_id}"

    @classmethod
    def get_session(cls, session_id: str) -> dict:
        payload = cache.get(cls._cache_key(session_id))
        return payload if isinstance(payload, dict) else {}

    @classmethod
    def save_session(cls, session_id: str, data: dict) -> None:
        cache.set(cls._cache_key(session_id), data, timeout=cls.TTL_SECONDS)

    @classmethod
    def clear_session(cls, session_id: str) -> None:
        cache.delete(cls._cache_key(session_id))


class ContextBuilderService:
    """Build contextual responses for farmer queries via WhatsApp/USSD."""

    RESPONSE_LIMIT = 155

    @staticmethod
    def _truncate(message: str) -> str:
        compact = "\n".join(line.strip() for line in str(message).splitlines() if line.strip())
        compact = compact[: ContextBuilderService.RESPONSE_LIMIT]
        return compact.strip()

    @staticmethod
    def _normalize_phone(phone_number: str) -> str:
        digits = "".join(ch for ch in str(phone_number or "") if ch.isdigit())
        if digits.startswith("260") and len(digits) >= 12:
            digits = "0" + digits[3:]
        elif len(digits) == 9 and digits.startswith(("7", "9")):
            digits = "0" + digits
        return digits

    @staticmethod
    def get_farmer_by_phone(phone_number: str):
        from apps.farmers.models import Farmer

        normalized = ContextBuilderService._normalize_phone(phone_number)
        if not normalized:
            return None

        local_no_zero = normalized[1:] if normalized.startswith("0") else normalized
        intl = f"+260{local_no_zero}" if local_no_zero else ""
        plain_intl = f"260{local_no_zero}" if local_no_zero else ""

        return (
            Farmer.objects.select_related("user", "camp", "camp__district", "camp__district__province")
            .filter(
                Q(phone_number__iexact=normalized)
                | Q(phone_number__iexact=intl)
                | Q(phone_number__iexact=plain_intl)
                | Q(user__phone_number__iexact=normalized)
                | Q(user__phone_number__iexact=intl)
                | Q(user__phone_number__iexact=plain_intl),
                is_deleted=False,
            )
            .first()
        )

    @staticmethod
    def _short_status(value: str) -> str:
        return str(value or "-").replace("_", " ").title()

    @staticmethod
    def _short_date(value) -> str:
        if not value:
            return "No date"
        if hasattr(value, "strftime"):
            return value.strftime("%d %b %Y")
        return str(value)

    @staticmethod
    def _payment_channel(payment) -> str:
        metadata = getattr(payment, "metadata", {}) or {}
        wallet_provider = str(metadata.get("wallet_provider") or "").strip()
        if wallet_provider:
            return wallet_provider.upper()
        if hasattr(payment, "get_provider_display"):
            return payment.get_provider_display()
        return str(getattr(payment, "provider", "Unknown")).replace("_", " ").title()

    @staticmethod
    def get_latest_payment(farmer) -> str:
        payment = farmer.payments.order_by("-created_at").first()
        if payment is None:
            return "No payments found."

        amount = f"{Decimal(payment.amount):,.2f}"
        message = (
            f"ZMW {amount} via {ContextBuilderService._payment_channel(payment)}\n"
            f"Ref: {payment.provider_reference or payment.id}\n"
            f"Status: {ContextBuilderService._short_status(payment.status)}\n"
            f"{ContextBuilderService._short_date(payment.created_at)}"
        )
        return ContextBuilderService._truncate(message)

    @staticmethod
    def get_payment_history(farmer) -> str:
        payments = list(farmer.payments.order_by("-created_at")[:3])
        if not payments:
            return "No recent payments found."

        lines = ["Last 3 payments:"]
        for payment in payments:
            amount = f"{Decimal(payment.amount):,.0f}"
            lines.append(
                f"{ContextBuilderService._short_date(payment.created_at)} ZMW {amount} {ContextBuilderService._short_status(payment.status)}"
            )
        return ContextBuilderService._truncate("\n".join(lines))

    @staticmethod
    def get_open_listings(farmer) -> str:
        from apps.marketplace.ussd import listings_summary

        return ContextBuilderService._truncate(listings_summary(farmer))

    @staticmethod
    def get_latest_listing(farmer) -> str:
        from apps.marketplace.ussd import listing_line, open_inquiry_count

        listing = farmer.listings.order_by("-created_at").first()
        if listing is None:
            return "You have not posted any listings yet."

        detail = (
            f"{listing_line(listing)}\n"
            f"Ref: {listing.reference_code}\n"
            f"Status: {ContextBuilderService._short_status(listing.status)}\n"
            f"Buyers interested: {open_inquiry_count(listing)}"
        )
        return ContextBuilderService._truncate(detail)

    @staticmethod
    def get_market_price(commodity: str) -> str:
        from apps.market_prices.services import PriceAlertService

        comparison = PriceAlertService.get_price_comparison(commodity)
        commodity_label = str(commodity or comparison.get("commodity") or "Commodity").title()
        reference_price = Decimal(comparison.get("reference_price") or 0)
        market = Decimal(comparison.get("znfu_open_market") or 0)
        pct_diff = float(comparison.get("market_vs_reference_pct") or 0)
        message = (
            f"{commodity_label}: ZMW {reference_price:.2f} (Reference)\n"
            f"ZMW {market:.2f} (Market)\n"
            f"{pct_diff:.1f}% diff"
        )
        return ContextBuilderService._truncate(message)

    @staticmethod
    def build_greeting(phone_number: str) -> str:
        from apps.authentication.services import UserService
        user = UserService.get_by_phone(phone_number)
        if user:
            display_name = (getattr(user, "full_name", "") or "Farmer").split()[0]
            return f"Muli bwanji, {display_name}! Welcome to Ulimi Connect. How can I help you today?"
        return "Welcome to Ulimi Connect. Please register on the platform to access all features."

    @staticmethod
    def build_price_response(commodity: str) -> str:
        from apps.market_prices.models import MarketPrice
        latest = (
            MarketPrice.objects.filter(commodity__iexact=commodity, is_active=True)
            .order_by("-recorded_at")
            .first()
        )
        if latest:
            return (
                f"{latest.get_commodity_display()} price: K{latest.price_zmw}/{latest.get_unit_display()} "
                f"from {latest.get_source_display()} ({latest.recorded_at.date()})"
            )
        return f"No price data available for {commodity}."

    @staticmethod
    def build_listing_status(phone_number: str) -> str:
        farmer = ContextBuilderService.get_farmer_by_phone(phone_number)
        if farmer is None:
            return "Phone number not registered."
        return ContextBuilderService.get_open_listings(farmer)


class WebhookService:
    """Process incoming WhatsApp and USSD messages."""

    COMMANDS = {"price": "build_price_response", "listings": "build_listing_status"}

    @staticmethod
    def handle_whatsapp(payload: dict) -> str:
        phone = payload.get("from", "")
        message = payload.get("text", {}).get("body", "").strip().lower()

        if not message:
            return ContextBuilderService.build_greeting(phone)

        parts = message.split(maxsplit=1)
        command = parts[0]

        if command == "price" and len(parts) > 1:
            return ContextBuilderService.build_price_response(parts[1])
        elif command in {"listings", "listing"}:
            return ContextBuilderService.build_listing_status(phone)
        else:
            return ContextBuilderService.build_greeting(phone)

    @staticmethod
    def handle_ussd(session_id: str, phone: str, text: str) -> str:
        """Delegate USSD flow to the dedicated Africa's Talking handler."""
        from .ussd_handler import USSDHandler

        return USSDHandler().handle(session_id, phone, text)


class WhatsAppCloudAPIService:
    """Send outbound WhatsApp messages through the Meta Cloud API."""

    @staticmethod
    def _api_url() -> str:
        base_url = getattr(settings, "WHATSAPP_API_BASE_URL", "https://graph.facebook.com/v21.0").rstrip("/")
        phone_number_id = getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
        return f"{base_url}/{phone_number_id}/messages"

    @staticmethod
    def is_configured() -> bool:
        return bool(
            getattr(settings, "WHATSAPP_API_TOKEN", "")
            and getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
        )

    @staticmethod
    def send_text_message(*, to_phone: str, body: str) -> dict:
        if not WhatsAppCloudAPIService.is_configured():
            logger.warning("WhatsApp Cloud API not configured; outbound message skipped")
            return {"status": "skipped", "reason": "WHATSAPP_NOT_CONFIGURED"}

        response = requests.post(
            WhatsAppCloudAPIService._api_url(),
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to_phone,
                "type": "text",
                "text": {"preview_url": False, "body": body},
            },
            headers={
                "Authorization": f"Bearer {settings.WHATSAPP_API_TOKEN}",
                "Content-Type": "application/json",
            },
            timeout=15,
        )
        response.raise_for_status()
        return response.json()
