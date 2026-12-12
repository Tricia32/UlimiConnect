"""Seed a small, repeatable demo marketplace: farmers, a buyer, listings, an inquiry and prices."""
from __future__ import annotations

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.authentication.models import OTPToken, User
from apps.farmers.models import Camp, Farmer
from apps.market_prices.models import MarketPrice
from apps.marketplace.models import BuyerProfile, ListingInquiry, ProduceListing
from apps.marketplace.services import ListingService

DEMO_PIN = "1234"

FARMERS = [
    # email, first, last, gender, NRC, primary crop, listings (produce, quantity, unit, price)
    (
        "farmer.demo@ulimiconnect.local", "Mary", "Banda", "F", "111111/11/1", "Maize",
        [("Maize", "25", "BAG_50KG", "280"), ("Groundnuts", "120", "KG", "38")],
    ),
    (
        "leader.demo@ulimiconnect.local", "Joseph", "Mwale", "M", "333333/33/3", "Tomatoes",
        [("Tomatoes", "40", "CRATE", "150"), ("Onions", "15", "BAG_25KG", "220")],
    ),
]

PRICES = [
    ("MAIZE", "REFERENCE", "280"),
    ("MAIZE", "ZNFU_MARKET", "310"),
    ("GROUNDNUTS", "ZNFU_MARKET", "1900"),
    ("SOYA_BEANS", "ZNFU_MARKET", "620"),
]


class Command(BaseCommand):
    help = "Seed demo accounts, farmer profiles, produce listings, a buyer inquiry and market prices."

    @transaction.atomic
    def handle(self, *args, **options):
        if not Camp.objects.exists():
            call_command("seed_zambia_locations")
        call_command("seed_signin_data")

        camp = (
            Camp.objects.select_related("district", "district__province")
            .filter(district__name__iexact="Chongwe")
            .first()
            or Camp.objects.select_related("district", "district__province").first()
        )
        officer = User.objects.get(email="officer.demo@ulimiconnect.local")
        if camp is not None:
            User.objects.filter(pk=officer.pk).update(
                camp_id=camp.id,
                district_id=camp.district_id,
                district=camp.district.name,
                province=camp.district.province.name,
                camp_extension=camp.name,
            )

        listings: list[ProduceListing] = []
        for email, first, last, gender, nrc, crop, produce in FARMERS:
            user = User.objects.get(email=email)
            farmer, _ = Farmer.all_objects.update_or_create(
                nrc_number=nrc,
                defaults={
                    "user": user,
                    "first_name": first,
                    "last_name": last,
                    "gender": gender,
                    "phone_number": user.phone_number,
                    "camp": camp,
                    "province": camp.district.province.name if camp else "Lusaka",
                    "district_text": camp.district.name if camp else "Chongwe",
                    "camp_extension": camp.name if camp else "",
                    "village": "Kanakantapa",
                    "primary_crop": crop,
                    "total_land_hectares": Decimal("3.5"),
                    "cultivated_hectares": Decimal("2.5"),
                    "mobile_money_number": user.phone_number,
                    "registered_by": officer,
                    "is_verified": True,
                    "verification_status": "VERIFIED",
                    "verified_by": officer,
                    "verified_at": timezone.now(),
                    "pin_hash": make_password(DEMO_PIN),
                    "is_default_pin": False,
                    "is_deleted": False,
                },
            )
            for name, quantity, unit, price in produce:
                existing = ProduceListing.objects.filter(
                    farmer=farmer, produce_name=name, status=ProduceListing.Status.ACTIVE
                ).first()
                listings.append(
                    existing
                    or ListingService.create_listing(
                        farmer=farmer,
                        produce_name=name,
                        quantity=quantity,
                        unit=unit,
                        price_zmw=price,
                        contact_consent=True,
                        created_by=user,
                    )
                )

        buyer = User.objects.get(email="buyer.demo@ulimiconnect.local")
        now = timezone.now()
        BuyerProfile.objects.get_or_create(
            user=buyer,
            defaults={
                "buyer_type": BuyerProfile.BuyerType.RESTAURANT,
                "organisation_name": "Demo Kitchen",
                "province": "Lusaka",
                "district_text": "Lusaka",
                "area": "Kabulonga",
                "terms_accepted_at": now,
                "contact_consent_at": now,
            },
        )
        # Created directly so that seeding never sends a real SMS.
        if listings and not ListingInquiry.objects.filter(listing=listings[0], buyer=buyer).exists():
            ListingInquiry.objects.create(
                listing=listings[0],
                buyer=buyer,
                message="Can I collect 10 bags on Friday?",
                quantity_wanted=Decimal("10"),
            )

        season_start = now.year if now.month >= 10 else now.year - 1
        season = f"{season_start}/{str(season_start + 1)[-2:]}"
        for commodity, source, price in PRICES:
            MarketPrice.objects.get_or_create(
                commodity=commodity,
                source=source,
                is_active=True,
                defaults={"price_zmw": Decimal(price), "season": season},
            )

        permanent_expiry = datetime(2099, 12, 31, 23, 59, 59, tzinfo=dt_timezone.utc)
        for u in User.objects.all():
            OTPToken.objects.update_or_create(
                user=u,
                code="123456",
                defaults={"is_used": False, "expires_at": permanent_expiry},
            )

        self.stdout.write(self.style.SUCCESS("Demo marketplace seeded."))
        self.stdout.write(f"Open listings: {ProduceListing.open_listings().count()}")
        self.stdout.write(f"USSD PIN for demo farmers: {DEMO_PIN}")
        self.stdout.write("Default DB OTP for seeded accounts: 123456")
