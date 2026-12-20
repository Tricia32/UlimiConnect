"""Aggregate indicators for a defined cohort of listings, without participant identities."""

import json
from datetime import date

from django.core.management.base import BaseCommand
from django.db.models import Count, F, Q
from django.db.models.functions import TruncDate

from apps.deliveries.models import Delivery
from apps.marketplace.models import ListingInquiry, ProduceListing


class Command(BaseCommand):
    help = "Summarise marketplace activity for listings created since a date, optionally by district."

    def add_arguments(self, parser):
        parser.add_argument("--since", type=date.fromisoformat, required=True)
        parser.add_argument("--district")

    def handle(self, *args, **options):
        lots = ProduceListing.objects.filter(created_at__date__gte=options["since"])
        if options["district"]:
            lots = lots.filter(district_text__iexact=options["district"])
        counts = lots.annotate(
            bidders=Count("inquiries__buyer", distinct=True, filter=Q(inquiries__offer_price__isnull=False))
        )
        accepted = ListingInquiry.objects.filter(
            listing__in=lots, accepted_at__isnull=False, status__in=["RESPONDED", "COMPLETED"]
        )
        trips = Delivery.objects.filter(
            inquiry__in=accepted, preferred_date__isnull=False, collected_at__isnull=False
        )
        self.stdout.write(
            json.dumps(
                {
                    "listings": lots.count(),
                    "ussd_listings": lots.filter(source="USSD").count(),
                    "listings_with_two_or_more_distinct_bidders": counts.filter(bidders__gte=2).count(),
                    "accepted_offers_excluding_cancellations": accepted.count(),
                    "agreed_before_ready_date": accepted.filter(
                        listing__available_from__gt=TruncDate("accepted_at")
                    ).count(),
                    "sales_confirmed_by_both": accepted.filter(
                        status="COMPLETED", received_at__isnull=False
                    ).count(),
                    "driver_pickups_recorded": trips.count(),
                    "driver_pickups_by_agreed_date": trips.filter(
                        preferred_date__gte=TruncDate("collected_at")
                    ).count(),
                },
                indent=2,
            )
        )
