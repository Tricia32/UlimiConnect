"""Short text helpers shared by the USSD menus and the WhatsApp bot."""
from __future__ import annotations

from decimal import Decimal
from django.utils.translation import gettext as _

from .models import ListingInquiry, ProduceListing

# Numbered choices shown on a basic phone. Farmers may also type any produce name.
PRODUCE_CHOICES = ["Maize", "Tomatoes", "Onions", "Cabbage", "Groundnuts", "Beans"]

UNIT_CHOICES = [
    ProduceListing.Unit.KG,
    ProduceListing.Unit.BAG_50KG,
    ProduceListing.Unit.CRATE,
    ProduceListing.Unit.BUNCH,
    ProduceListing.Unit.EACH,
    ProduceListing.Unit.MEDA,
]


def produce_menu() -> str:
    return "\n".join(f"{index} {_(name)}" for index, name in enumerate(PRODUCE_CHOICES, start=1))


def unit_menu() -> str:
    return "\n".join(
        f"{index} {ProduceListing.Unit(unit).label}" for index, unit in enumerate(UNIT_CHOICES, start=1)
    )


def resolve_produce(entry: str) -> str | None:
    """A menu number or a typed produce name."""
    value = " ".join(str(entry or "").split())
    if not value:
        return None
    if value.isdigit():
        index = int(value)
        return PRODUCE_CHOICES[index - 1] if 1 <= index <= len(PRODUCE_CHOICES) else None
    return value[:100].title() if len(value) >= 2 else None


def resolve_unit(entry: str) -> str | None:
    value = str(entry or "").strip()
    if value.isdigit() and 1 <= int(value) <= len(UNIT_CHOICES):
        return UNIT_CHOICES[int(value) - 1]
    return None


def parse_amount(entry: str) -> Decimal | None:
    try:
        amount = Decimal(str(entry or "").strip().replace(",", "."))
    except Exception:  # noqa: BLE001
        return None
    return amount if amount.is_finite() and 0 < amount < 10**10 and amount.as_tuple().exponent >= -2 else None


def _trim(value: Decimal) -> str:
    text = f"{Decimal(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def listing_line(listing: ProduceListing) -> str:
    """e.g. `Maize 10 50 kg bag K250`."""
    return (
        f"{listing.produce_name} {_trim(listing.quantity)} {listing.get_unit_display()} "
        f"K{_trim(listing.price_zmw)}"
    )


def open_listings_for(farmer, limit: int = 4) -> list[ProduceListing]:
    return list(ProduceListing.open_listings().filter(farmer=farmer).order_by("-created_at")[:limit])


def open_inquiry_count(listing: ProduceListing) -> int:
    return listing.inquiries.filter(status__in=ListingInquiry.ACTIVE_STATUSES).count()


def listings_summary(farmer, limit: int = 3) -> str:
    listings = open_listings_for(farmer, limit)
    if not listings:
        return "You have no open listings."
    lines = ["Open listings:"]
    for listing in listings:
        lines.append(f"{listing_line(listing)} ({open_inquiry_count(listing)} buyers)")
    return "\n".join(lines)
