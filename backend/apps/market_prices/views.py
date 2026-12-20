"""Market prices API views."""
from importlib import import_module

from django.core.cache import cache
from django.db.models import OuterRef, Subquery
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated

api_utils = import_module("utils.api")

from apps.authentication.permissions import IsPlatformStaff, IsFarmer

from .models import MarketPrice
from .serializers import MarketPriceSerializer
from .services import PriceAlertService


class IsFarmerOrPlatformStaff(BasePermission):
    def has_permission(self, request, view):
        return IsFarmer().has_permission(request, view) or IsPlatformStaff().has_permission(request, view)


class MarketPriceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = MarketPriceSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["commodity", "source", "province", "district", "market_name", "season", "unit", "is_active"]

    def get_permissions(self):
        if self.action == "comparison":
            return [IsFarmerOrPlatformStaff()]
        return [(p() if callable(p) else p) for p in self.permission_classes]

    def get_queryset(self):
        if self.action == "retrieve":
            return MarketPrice.objects.all().order_by("-recorded_at")

        latest_price_ids = (
            MarketPrice.objects.filter(
                commodity=OuterRef("commodity"),
                source=OuterRef("source"), unit=OuterRef("unit"), district=OuterRef("district"),
                province=OuterRef("province"), market_name=OuterRef("market_name"),
                is_active=True,
            )
            .order_by("-recorded_at")
            .values("id")[:1]
        )
        return (
            MarketPrice.objects.filter(is_active=True, id=Subquery(latest_price_ids))
            .order_by("commodity", "source")
        )

    @action(detail=False, methods=["get"], url_path="comparison/(?P<commodity>[^/.]+)")
    def comparison(self, request, commodity=None):
        cache_key = f"pricepulse:{(commodity or '').upper()}"
        payload = cache.get(cache_key)
        if payload is None:
            payload = PriceAlertService.get_price_comparison(commodity or "")
            cache.set(cache_key, payload, timeout=60 * 60)
        return api_utils.data_response(payload)
