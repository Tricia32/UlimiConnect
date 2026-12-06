"""Analytics API views."""
from importlib import import_module
import math
from uuid import UUID

from django.core.cache import cache
from django.db.models import CharField, Count, F, Q, Value
from django.db.models.functions import Coalesce, NullIf
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

api_utils = import_module("utils.api")

from apps.authentication.permissions import (
    IsPlatformStaff,
    IsFieldStaff,
)
from apps.farmers.district_services import DistrictDashboardService

from .models import FarmerConsentKey, FarmerCreditScore, YieldPrediction
from .serializers import (
    FarmerConsentKeyCreateSerializer,
    FarmerConsentKeySerializer,
    FarmerCreditScorePublicSerializer,
    FarmerCreditScoreSerializer,
    FarmerScoreComputeSerializer,
    YieldPredictionRequestSerializer,
)
from .services import FarmerCreditScoringService


class FarmerDensityView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _base_queryset(province: str = ""):
        farmer_model = getattr(import_module("apps.farmers.models"), "Farmer")
        queryset = farmer_model.all_objects.filter(is_deleted=False)
        if province:
            queryset = queryset.filter(
                Q(province__iexact=province)
                | Q(district_ref__province__name__iexact=province)
                | Q(camp__district__province__name__iexact=province)
            )
        return queryset

    @staticmethod
    def _quintile_thresholds(values):
        if not values:
            return [0, 0, 0, 0]
        ordered = sorted(values)

        def at_ratio(ratio: float):
            index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * ratio) - 1))
            return ordered[index]

        return [at_ratio(0.2), at_ratio(0.4), at_ratio(0.6), at_ratio(0.8)]

    @classmethod
    def _density_band(cls, count: int, thresholds):
        q1, q2, q3, q4 = thresholds
        if count <= q1:
            return "VERY_LOW"
        if count <= q2:
            return "LOW"
        if count <= q3:
            return "MEDIUM"
        if count <= q4:
            return "HIGH"
        return "VERY_HIGH"

    def get(self, request):
        province = str(request.query_params.get("province") or "").strip()
        cache_key = f"analytics:farmer-density:{province.lower() or 'all'}"
        cached = cache.get(cache_key)
        if cached is not None:
            return api_utils.data_response(cached)

        queryset = (
            self._base_queryset(province)
            .annotate(
                district_name=Coalesce(
                    NullIf(F("district_text"), Value("")),
                    F("district_ref__name"),
                    F("camp__district__name"),
                    Value("Unknown"),
                    output_field=CharField(),
                ),
                province_name=Coalesce(
                    NullIf(F("province"), Value("")),
                    F("district_ref__province__name"),
                    F("camp__district__province__name"),
                    Value("Unknown"),
                    output_field=CharField(),
                ),
            )
            .exclude(district_name="")
            .values("district_name", "province_name")
            .annotate(farmer_count=Count("id"))
            .order_by("province_name", "district_name")
        )

        rows = list(queryset)
        thresholds = self._quintile_thresholds([row["farmer_count"] for row in rows])
        payload = [
            {
                "district": row["district_name"],
                "province": row["province_name"],
                "farmer_count": row["farmer_count"],
                "density_band": self._density_band(row["farmer_count"], thresholds),
            }
            for row in rows
        ]

        cache.set(cache_key, payload, timeout=3600)
        return api_utils.data_response(payload)


class FarmerVerificationSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        province = str(request.query_params.get("province") or "").strip()
        cache_key = f"analytics:farmer-verification-summary:{province.lower() or 'all'}"
        cached = cache.get(cache_key)
        if cached is not None:
            return api_utils.data_response(cached)

        farmer_model = getattr(import_module("apps.farmers.models"), "Farmer")
        queryset = farmer_model.all_objects.filter(is_deleted=False)
        if province:
            queryset = queryset.filter(
                Q(province__iexact=province)
                | Q(district_ref__province__name__iexact=province)
                | Q(camp__district__province__name__iexact=province)
            )

        payload = {
            "unverified_farmers": queryset.filter(is_verified=False).count(),
            "verified_farmers": queryset.filter(is_verified=True).count(),
            "total_farmers": queryset.count(),
        }
        cache.set(cache_key, payload, timeout=3600)
        return api_utils.data_response(payload)


class CreditScoreCursorPagination(import_module("utils.pagination").UlimiConnectCursorPagination):
    ordering = ("-computed_at", "-id")


class CreditScoreViewSet(viewsets.ReadOnlyModelViewSet):
    """List, retrieve, and compute farmer credit scores.

    GET  /analytics/credit-scores/          → list (cursor paginated, 50/page)
    GET  /analytics/credit-scores/{id}/     → retrieve
    POST /analytics/credit-scores/compute/  → compute and persist
    """

    queryset = FarmerCreditScore.objects.select_related("farmer", "farmer__user").all()
    serializer_class = FarmerCreditScoreSerializer
    permission_classes = [IsAuthenticated]
    ordering = ("-computed_at", "-id")
    pagination_class = CreditScoreCursorPagination

    @staticmethod
    def _farmer_model():
        return getattr(import_module("apps.farmers.models"), "Farmer")

    @staticmethod
    def _permission_class(name: str):
        return getattr(import_module("apps.authentication.permissions"), name)

    def get_permissions(self):
        if self.action in {"compute", "latest", "issue_consent_key"}:
            return [IsAuthenticated(), (self._permission_class("IsPlatformStaff") | self._permission_class("IsFarmer"))()]
        return [IsAuthenticated(), (self._permission_class("IsPlatformStaff") | self._permission_class("IsFarmer"))()]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if getattr(user, "role", None) in {"farmer", "farmer_cooperative_leader", "cooperative_leader"}:
            queryset = queryset.filter(farmer__user=user)
        farmer_id = self.request.query_params.get("farmer_id")
        season = self.request.query_params.get("season")
        if farmer_id:
            queryset = queryset.filter(farmer_id=farmer_id)
        if season:
            queryset = queryset.filter(season=season)
        return queryset

    def _resolve_farmer(self, farmer_id=None):
        farmer_model = self._farmer_model()
        user = self.request.user
        if getattr(user, "role", None) in {"farmer", "farmer_cooperative_leader", "cooperative_leader"}:
            own_farmer = getattr(user, "farmer_profile", None)
            if own_farmer is None:
                raise PermissionDenied("Farmer profile not found.")
            if farmer_id and str(own_farmer.id) != str(farmer_id):
                raise PermissionDenied("You can only access your own FarmerScore.")
            return own_farmer

        if not farmer_id:
            raise ValidationError({"farmer_id": ["This field is required for staff requests."]})

        try:
            return farmer_model.objects.get(pk=farmer_id)
        except farmer_model.DoesNotExist as exc:
            raise NotFound("Farmer not found.") from exc

    @action(detail=False, methods=["post"])
    def compute(self, request):
        """POST /analytics/credit-scores/compute/

        Accepts {farmer_id, season}, calls FarmerCreditScoringService.compute_score(),
        saves to FarmerCreditScore, returns full result dict.
        """
        serializer = FarmerScoreComputeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = dict(serializer.validated_data)
        farmer = self._resolve_farmer(payload.get("farmer_id"))
        season = payload.get("season") or FarmerCreditScoringService.current_season()
        score = FarmerCreditScoringService.compute(farmer, season=season, force=True)
        return api_utils.data_response(FarmerCreditScoreSerializer(score).data)

    @action(detail=False, methods=["get"], url_path="latest")
    def latest(self, request):
        farmer = self._resolve_farmer(request.query_params.get("farmer_id"))
        season = request.query_params.get("season") or FarmerCreditScoringService.current_season()
        score = FarmerCreditScoringService.get_latest_score(farmer, season=season, compute_if_missing=True)
        return api_utils.data_response(FarmerCreditScoreSerializer(score).data)

    @action(detail=False, methods=["post"], url_path="consent-keys")
    def issue_consent_key(self, request):
        serializer = FarmerConsentKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = dict(serializer.validated_data)
        farmer = self._resolve_farmer(payload.get("farmer_id"))
        consent = FarmerCreditScoringService.issue_consent_key(
            farmer,
            season=payload.get("season") or FarmerCreditScoringService.current_season(),
            issued_by=request.user,
            expires_in_days=payload.get("expires_in_days", 30),
            purpose=payload.get("purpose", ""),
        )
        return api_utils.data_response(FarmerConsentKeySerializer(consent, context={"request": request}).data, status.HTTP_201_CREATED)

    @extend_schema(
        summary="Credit score explanation",
        description="Structured breakdown of inputs and rationale for this stored FarmerCreditScore record.",
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"], url_path="explanation")
    def explanation(self, request, pk=None):
        """GET .../credit-scores/{id}/explanation/"""
        score_obj = self.get_object()
        payload = FarmerCreditScoringService.explanation_payload(score_obj)
        return api_utils.data_response(payload)


class PublicCreditScoreView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, consent_key: str):
        try:
            consent, score = FarmerCreditScoringService.resolve_public_score(consent_key)
        except FarmerConsentKey.DoesNotExist:
            return api_utils.detail_response("Consent key not found.", status.HTTP_404_NOT_FOUND)
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except LookupError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_404_NOT_FOUND)

        payload = {
            "consent": FarmerConsentKeySerializer(consent, context={"request": request}).data,
            "score": FarmerCreditScorePublicSerializer(score).data,
        }
        return api_utils.data_response(payload)


class YieldPredictionView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _permission_class(name: str):
        return getattr(import_module("apps.authentication.permissions"), name)

    def get_permissions(self):
        return [
            IsAuthenticated(),
            (
                self._permission_class("IsPlatformStaff")
                | self._permission_class("IsSystemAdmin")
            )(),
        ]

    @extend_schema(request=YieldPredictionRequestSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        from .services import HarvestIQService

        serializer = YieldPredictionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = HarvestIQService.predict(**serializer.validated_data)
        return api_utils.data_response(result)


class YieldPredictionConfidenceView(APIView):
    """GET /analytics/yield-prediction/{id}/confidence/"""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _permission_class(name: str):
        return getattr(import_module("apps.authentication.permissions"), name)

    def get_permissions(self):
        return [
            IsAuthenticated(),
            (
                self._permission_class("IsPlatformStaff")
                | self._permission_class("IsSystemAdmin")
            )(),
        ]

    @extend_schema(
        summary="Yield prediction confidence",
        description="Uncertainty and confidence breakdown for a stored YieldPrediction record.",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, pk):
        from .services import HarvestIQService

        try:
            pred = YieldPrediction.objects.select_related("farmer", "farmer__user").get(pk=pk)
        except YieldPrediction.DoesNotExist:
            raise NotFound("Yield prediction not found.") from None
        payload = HarvestIQService.confidence_detail(pred)
        return api_utils.data_response(payload)


_TIMELINE_VIEWER_ROLES = IsFieldStaff.allowed_roles


class FarmerActivityTimelineView(APIView):
    """GET /analytics/farmers/{farmer_id}/activity-timeline/ — consolidated farmer events."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Farmer activity timeline",
        description="Listings, payments and CropGuard events for a farmer (newest first).",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, farmer_id):
        try:
            fid = UUID(str(farmer_id))
        except ValueError:
            return api_utils.detail_response("Invalid farmer id.", status.HTTP_400_BAD_REQUEST)

        role = (getattr(request.user, "role", None) or "").lower()
        farmer_family = {"farmer", "farmer_cooperative_leader"}
        if role in farmer_family:
            fp = getattr(request.user, "farmer_profile", None)
            if not fp or fp.id != fid:
                raise PermissionDenied("You may only view your own activity timeline.")
        elif role == "moderator":
            if not DistrictDashboardService.farmers_queryset(request.user).filter(pk=fid).exists():
                raise PermissionDenied("Farmer is outside your district scope.")
        elif role not in _TIMELINE_VIEWER_ROLES:
            raise PermissionDenied("Insufficient permissions to view this timeline.")

        from .services.farmer_activity import build_farmer_activity_timeline

        try:
            lim = int(request.query_params.get("limit", "100"))
        except ValueError:
            lim = 100
        lim = max(1, min(lim, 500))
        rows = build_farmer_activity_timeline(fid, limit=lim)
        return api_utils.data_response({"farmer_id": str(fid), "events": rows})
