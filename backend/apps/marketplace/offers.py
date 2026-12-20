"""One sale per lot. Drivers see the route and load, never the competing prices."""

from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.deliveries.models import Delivery
from apps.deliveries.services import driver_is_available, notify_status

from .models import HaulQuote, ListingInquiry, ProduceListing
from .services import MarketplaceError, MarketplacePermissionError, _send_sms


def cash(value):
    return str(value.quantize(Decimal("0.01")))


def terms(offer):
    if offer.offer_price is None:
        return None
    gross = offer.quantity_wanted * offer.offer_price
    delivery = offer.deliveries.first() if offer.accepted_at else None
    choices = []
    if delivery:
        choices.append(
            {
                "driver": delivery.driver.full_name if delivery.driver else "Awaiting driver",
                "fee": cash(delivery.transport_cost_zmw),
                "net": cash(gross - delivery.transport_cost_zmw),
            }
        )
    elif not offer.destination:
        choices.append({"driver": "Buyer collects", "fee": "0.00", "net": cash(gross)})
    else:
        for quote in offer.quotes.select_related("driver__driver_profile"):
            if driver_is_available(quote.driver)[0]:
                choices.append(
                    {
                        "id": str(quote.pk),
                        "driver": quote.driver.full_name,
                        "fee": cash(quote.fee),
                        "net": cash(gross - quote.fee),
                    }
                )
    return {
        "gross": cash(gross),
        "options": choices,
        "unit": offer.listing.get_unit_display(),
        "delivery": delivery.status if delivery else None,
        "open": offer.status == "OPEN"
        and offer.listing.is_open
        and offer.pickup_date >= timezone.localdate(),
    }


def loads(driver):
    ok, reason = driver_is_available(driver)
    if not ok:
        raise MarketplacePermissionError(reason)
    return (
        ListingInquiry.objects.filter(
            listing__in=ProduceListing.open_listings(),
            status="OPEN",
            offer_price__isnull=False,
            pickup_date__gte=timezone.localdate(),
            listing__farmer__is_verified=True,
        )
        .exclude(destination="")
        .select_related("listing")
        .order_by("pickup_date", "id")
    )


@transaction.atomic
def quote_load(driver, inquiry_id, fee):
    offer = loads(driver).select_for_update().filter(pk=inquiry_id).first()
    if not offer:
        raise MarketplaceError("This load is no longer available.")
    quote, created = HaulQuote.objects.get_or_create(inquiry=offer, driver=driver, defaults={"fee": fee})
    if not created and quote.fee != fee:
        raise MarketplaceError("You have already quoted for this load.")
    if created:
        transaction.on_commit(
            lambda: _send_sms(
                offer.listing.farmer.phone_number,
                f"Ulimi Connect: transport quote K{fee} for {offer.listing.reference_code}, {offer.pickup_date}. Review your offers.",
            )
        )
    return quote


@transaction.atomic
def accept(offer, user, quote_id=None):
    listing = ProduceListing.objects.select_for_update().get(pk=offer.listing_id)
    offer = ListingInquiry.objects.select_for_update().get(pk=offer.pk)
    if not user or listing.farmer.user_id != user.pk or not listing.farmer.is_verified:
        raise MarketplacePermissionError("Only the verified seller can agree to collection.")
    if (
        not listing.is_open
        or offer.status != "OPEN"
        or not offer.offer_price
        or offer.quantity_wanted != listing.quantity
        or offer.pickup_date < max(timezone.localdate(), listing.available_from)
        or not offer.buyer.is_active
    ):
        raise MarketplaceError("Offer unavailable. Refresh the listing.")
    if Delivery.objects.filter(
        farmer=listing.farmer, notes="USSD " + listing.reference_code, status__in=Delivery.ACTIVE_STATUSES
    ).exists():
        raise MarketplaceError(
            "An independent pickup is open for this lot. Contact operations before booking."
        )
    if not offer.destination and quote_id:
        raise MarketplaceError("This buyer is collecting.")
    if offer.destination:
        quote = offer.quotes.filter(pk=quote_id).select_related("driver").first()
        if not quote or not driver_is_available(quote.driver)[0]:
            raise MarketplaceError("Select an available transport quote.")
        # A driver commits to this route and date by quoting for it.
        delivery = Delivery(
            farmer=listing.farmer,
            buyer=offer.buyer,
            inquiry=offer,
            produce=listing.produce_name,
            quantity=listing.quantity,
            unit=listing.get_unit_display(),
            pickup=listing.location_note or listing.district_text or listing.province or "Farm",
            pickup_lat=listing.meeting_lat,
            pickup_lng=listing.meeting_lng,
            destination=offer.destination,
            preferred_date=offer.pickup_date,
            buyer_name=offer.buyer.full_name,
            buyer_phone=offer.buyer.phone_number,
            transport_cost_zmw=quote.fee,
            cost_payer=Delivery.CostPayer.FARMER,
            driver=quote.driver,
            status=Delivery.Status.ASSIGNED,
            created_by=user,
            transporter=getattr(getattr(quote.driver, "driver_profile", None), "transporter", None),
        )
        delivery._event_actor = user
        delivery._event_message = "Farmer accepted the driver's quote."
        delivery.save()
        transaction.on_commit(lambda: notify_status(delivery, Delivery.Status.ASSIGNED), robust=True)
    listing.status = ProduceListing.Status.RESERVED
    listing.save(update_fields=["status", "updated_at"])
    listing.inquiries.filter(status__in=ListingInquiry.ACTIVE_STATUSES).exclude(pk=offer.pk).update(
        status="DECLINED", updated_at=timezone.now()
    )
    offer.status = "RESPONDED"
    offer.accepted_at = offer.responded_at = timezone.now()
    offer.save()
    transaction.on_commit(
        lambda: _send_sms(
            offer.buyer.phone_number,
            f"Ulimi Connect: offer accepted for {listing.reference_code}. Collection {offer.pickup_date}.",
        )
    )
    return offer


@transaction.atomic
def receive(offer, user):
    offer = ListingInquiry.objects.select_for_update().get(pk=offer.pk)
    if user.pk != offer.buyer_id:
        raise MarketplacePermissionError("Only the buyer can confirm receipt.")
    if not offer.accepted_at or offer.status != "RESPONDED" or offer.pickup_date > timezone.localdate():
        raise MarketplaceError("Receipt can be confirmed from the agreed collection date.")
    if offer.destination and not offer.deliveries.filter(status="DELIVERED").exists():
        raise MarketplaceError("The driver must finish delivery first.")
    if not offer.received_at:
        offer.received_at = timezone.now()
        offer.save(update_fields=["received_at", "updated_at"])
    return offer
