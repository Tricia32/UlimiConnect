"""Management command to verify location coverage after migration."""
from django.core.management.base import BaseCommand

from apps.farmers.models import Camp, District, Farmer, Province


class Command(BaseCommand):
    help = (
        "Print a location coverage report: farmers without a camp, "
        "camps with no farmers, and districts with fewer than 3 camps."
    )

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("\n=== Location Coverage Report ===\n"))

        # 1. Farmers with camp_id = NULL
        null_camp_count = Farmer.all_objects.filter(camp__isnull=True, is_deleted=False).count()
        if null_camp_count > 0:
            self.stdout.write(
                self.style.WARNING(f"  ⚠  {null_camp_count} farmer(s) with camp_id = NULL (need re-assignment)")
            )
        else:
            self.stdout.write(self.style.SUCCESS("  ✓  All active farmers have a camp assigned"))

        # 2. Camps with no farmers
        empty_camps = Camp.objects.filter(farmers__isnull=True).count()
        total_camps = Camp.objects.count()
        self.stdout.write(f"  ℹ  {empty_camps}/{total_camps} camp(s) have no registered farmers")

        # 3. Districts with fewer than 3 camps
        from django.db.models import Count

        districts_low_camps = (
            District.objects.annotate(camp_count=Count("camps"))
            .filter(camp_count__lt=3)
            .order_by("name")
        )
        if districts_low_camps.exists():
            self.stdout.write(self.style.WARNING(f"\n  ⚠  {districts_low_camps.count()} district(s) with < 3 camps:"))
            for d in districts_low_camps[:20]:
                self.stdout.write(f"      - {d.name} ({d.province.name}): {d.camp_count} camp(s)")
        else:
            self.stdout.write(self.style.SUCCESS("  ✓  All districts have ≥ 3 camps"))

        # Summary
        provinces = Province.objects.count()
        districts = District.objects.count()
        self.stdout.write(
            f"\n  📊  Totals: {provinces} provinces, {districts} districts, {total_camps} camps\n"
        )
