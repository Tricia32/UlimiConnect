from django.core.management.base import BaseCommand, CommandError
from requests import RequestException

from apps.market_prices.zamace import sync_zamace


class Command(BaseCommand):
    help = "Import ZAMACE public spot and historical ZMW quotes"

    def handle(self, *args, **options):
        try:
            counts = sync_zamace()
        except (RequestException, ValueError) as exc:
            raise CommandError(f"ZAMACE sync failed: {exc}") from exc
        self.stdout.write(f"ZAMACE: {counts['spot']} spot, {counts['history']} historical")
