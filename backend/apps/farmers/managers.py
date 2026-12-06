"""
Custom managers for the Farmer model.
"""
from django.db import models


class ActiveFarmerManager(models.Manager):
    """Default manager that filters out soft-deleted farmers."""

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)

    def by_province(self, province: str):
        return self.get_queryset().filter(province__iexact=province)

    def by_district(self, district: str):
        return self.get_queryset().filter(district__iexact=district)

    def by_camp(self, camp: str):
        return self.get_queryset().filter(camp_extension__iexact=camp)

    def by_cooperative(self, cooperative_name: str):
        return self.get_queryset().filter(cooperative_name__iexact=cooperative_name)

    def verified(self):
        return self.get_queryset().filter(is_verified=True)

    def unverified(self):
        return self.get_queryset().filter(is_verified=False)
