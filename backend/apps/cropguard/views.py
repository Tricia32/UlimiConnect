from __future__ import annotations

import uuid
from typing import Any, cast
from importlib import import_module

from django.contrib.gis.geos import Point
from django.core.exceptions import PermissionDenied
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

api_utils = import_module("utils.api")

from .models import CropGuardAdvisory, CropGuardDetection
from .serializers import (
    AdvisorySerializer,
    CropGuardDetectionDetailSerializer,
    CropGuardDetectionListSerializer,
    DetectionCreateSerializer,
    FarmerDetectionSerializer,
    PresignedUploadURLSerializer,
)
from .services import DetectionService, OutbreakAlertService
from apps.farmers.district_services import DistrictDashboardService


class CropGuardViewSet(viewsets.ModelViewSet):
    queryset = CropGuardDetection.objects.select_related("farmer", "submitted_by", "verified_by")

    @staticmethod
    def _permission_class(name: str):
        return getattr(import_module("apps.authentication.permissions"), name)

    @staticmethod
    def _farmer_model():
        return getattr(import_module("apps.farmers.models"), "Farmer")

    @staticmethod
    def _resolved_farmer(request, farmer_id):
        farmer_model = CropGuardViewSet._farmer_model()
        if request.user.role in {"farmer", "farmer_cooperative_leader", "cooperative_leader"}:
            farmer = getattr(request.user, "farmer_profile", None)
            if not farmer:
                raise PermissionDenied("Farmer profile not found")
            if farmer_id and str(farmer.id) != str(farmer_id):
                raise PermissionDenied("You can only submit detections for your own profile")
            return farmer

        return farmer_model.objects.get(pk=farmer_id)

    def get_permissions(self):
        match self.action:
            case "outbreak_map":
                return [IsAuthenticated(), (self._permission_class("IsCampExtensionOfficer") | self._permission_class("IsPlatformStaff"))()]
            case "list" | "retrieve" | "verify" | "by_camp" | "hotspots":
                return [IsAuthenticated(), (self._permission_class("IsCampExtensionOfficer") | self._permission_class("IsPlatformStaff"))()]
            case "upload_url" | "create":
                return [IsAuthenticated(), (self._permission_class("IsFarmer") | self._permission_class("IsCampExtensionOfficer"))()]
            case "my_detections" | "get_advisory" | "alert_staff":
                return [IsAuthenticated(), self._permission_class("IsFarmer")()]
            case _:
                return [IsAuthenticated(), self._permission_class("IsSystemAdmin")()]

    def get_serializer_class(self):
        match self.action:
            case "list":
                return CropGuardDetectionListSerializer
            case "create":
                return DetectionCreateSerializer
            case "my_detections":
                return FarmerDetectionSerializer
            case _:
                return CropGuardDetectionDetailSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == "farmer" and self.action != "get_advisory":
            queryset = queryset.filter(farmer__user=user)
        elif user.role in {"moderator", "camp_extension_officer"}:
            queryset = DistrictDashboardService._scope_queryset(queryset, user, related_prefix="farmer")

        if self.action == "list":
            params = self.request.query_params
            if farmer_id := params.get("farmer_id"):
                queryset = queryset.filter(farmer_id=farmer_id)
            if camp := params.get("camp"):
                queryset = queryset.filter(camp__iexact=camp)
            if disease_label := params.get("disease_label"):
                queryset = queryset.filter(disease_label__iexact=disease_label)
            if severity := params.get("severity"):
                queryset = queryset.filter(severity=severity)
            if is_verified := params.get("is_verified"):
                queryset = queryset.filter(is_verified=(is_verified.lower() == "true"))
            if submitted_by_role := params.get("submitted_by_role"):
                queryset = queryset.filter(submitted_by_role=submitted_by_role)
            if date_from := params.get("date_from"):
                queryset = queryset.filter(created_at__date__gte=date_from)
            if date_to := params.get("date_to"):
                queryset = queryset.filter(created_at__date__lte=date_to)
            if district := params.get("district"):
                queryset = queryset.filter(farmer__district__iexact=district)

        return queryset

    @action(detail=False, methods=["post"], url_path="upload-url")
    def upload_url(self, request):
        detection_id = uuid.uuid4()
        payload = DetectionService.get_presigned_upload_url(
            detection_id=detection_id,
            submitted_by=request.user,
            request=request,
        )
        return api_utils.data_response(PresignedUploadURLSerializer(payload).data, status.HTTP_200_OK)

    def create(self, request, *args, **kwargs):
        serializer = DetectionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)

        try:
            farmer = self._resolved_farmer(request, validated["farmer_id"])
        except self._farmer_model().DoesNotExist:
            return api_utils.detail_response("Farmer not found.", status.HTTP_404_NOT_FOUND)
        gps_lat = validated.get("gps_lat")
        gps_lng = validated.get("gps_lng")
        gps_location = Point(float(gps_lng), float(gps_lat), srid=4326) if gps_lat and gps_lng else None

        detection = DetectionService.create_detection(
            farmer=farmer,
            submitted_by=request.user,
            image_r2_key=validated["image_r2_key"],
            disease_label=validated["disease_label"],
            confidence=validated["confidence"],
            severity=validated["severity"],
            gps_location=gps_location,
            public_base_url=request.build_absolute_uri("/").rstrip("/"),
        )

        return api_utils.data_response(CropGuardDetectionDetailSerializer(detection).data, status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], url_path="my-detections")
    def my_detections(self, request):
        farmer = getattr(request.user, "farmer_profile", None)
        if not farmer:
            raise PermissionDenied("Farmer profile not found")
        detections = DetectionService.get_farmer_detections(farmer.id, request.user)
        return api_utils.data_response(FarmerDetectionSerializer(detections, many=True).data, status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        detection = DetectionService.verify_farmer_submission(pk, request.user)
        return api_utils.data_response(CropGuardDetectionDetailSerializer(detection).data, status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="by-camp")
    def by_camp(self, request):
        queryset = self.get_queryset()
        camp = request.query_params.get("camp", "")
        if camp:
            queryset = queryset.filter(camp__iexact=camp)
        page = self.paginate_queryset(queryset)
        if page is not None:
            return api_utils.data_response(CropGuardDetectionListSerializer(page, many=True).data, status.HTTP_200_OK)
        return api_utils.data_response(CropGuardDetectionListSerializer(queryset, many=True).data, status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="hotspots")
    def hotspots(self, request):
        district_id = request.query_params.get("district_id")
        data = OutbreakAlertService.get_outbreak_map_data(district_id=district_id)
        return api_utils.data_response(data, status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="outbreak-map")
    def outbreak_map(self, request):
        district_id = request.query_params.get("district_id")
        data = OutbreakAlertService.get_outbreak_map_data(district_id=district_id)
        return api_utils.data_response(data, status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="alert-staff")
    def alert_staff(self, request, pk=None):
        detection = DetectionService.alert_staff(pk, request.user)
        return api_utils.data_response(CropGuardDetectionDetailSerializer(detection).data, status.HTTP_200_OK)
    @action(detail=True, methods=["get"], url_path="advisory")
    def get_advisory(self, request, pk=None):
        detection = self.get_object()
        farmer = getattr(request.user, "farmer_profile", None)
        if not farmer or str(detection.farmer_id) != str(farmer.id):
            raise PermissionDenied("Cannot access advisory for another farmer")

        advisory = CropGuardAdvisory.objects.filter(
            disease_label__iexact=detection.disease_label,
            severity=detection.severity,
        ).first()
        if not advisory:
            return api_utils.detail_response("No advisory available.", status.HTTP_404_NOT_FOUND)

        lang = request.query_params.get("lang", "en").lower()
        text_map = {
            "en": advisory.advisory_text_en,
            "bem": advisory.advisory_text_bem or advisory.advisory_text_en,
            "nya": advisory.advisory_text_nya or advisory.advisory_text_en,
            "toi": advisory.advisory_text_toi or advisory.advisory_text_en,
        }

        payload = {
            "disease_label": advisory.disease_label,
            "severity": advisory.severity,
            "advisory_text": text_map.get(lang, advisory.advisory_text_en),
            "treatment_steps": advisory.treatment_steps,
            "advisory_text_bem": advisory.advisory_text_bem,
            "advisory_text_nya": advisory.advisory_text_nya,
            "advisory_text_toi": advisory.advisory_text_toi,
        }
        return api_utils.data_response(AdvisorySerializer(payload).data, status.HTTP_200_OK)
