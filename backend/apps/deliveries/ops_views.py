"""Operations workspace API for administrators and authorised extension officers: /api/v1/operations/.

Farmers and drivers keep using /api/v1/deliveries/ from the mobile app.
"""
from __future__ import annotations

from auditlog.models import LogEntry
from django.contrib.auth.models import Group
from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User
from apps.marketplace.models import BuyerProfile, ListingInquiry
from utils.audit import log_audit_event

from . import services
from .models import Delivery, DeliveryDocument, DriverProfile, FarmerConsent, TemperatureReading, Transporter
from .ops_serializers import (
    AssignSerializer,
    BuyerRecordSerializer,
    ColdChainSerializer,
    ConsentInputSerializer,
    DeliveryCreateSerializer,
    DeliveryDetailSerializer,
    DeliveryListSerializer,
    DeliveryUpdateSerializer,
    DocumentUploadSerializer,
    DriverProfileSerializer,
    DriverRecordSerializer,
    FarmerConsentSerializer,
    FarmerRecordSerializer,
    MarketplaceDealSerializer,
    OpsDocumentSerializer,
    TemperatureReadingSerializer,
    TransitionSerializer,
    TransporterSerializer,
)
from .permissions import (
    ACCESS_ADMIN,
    OPERATIONS_OFFICER_GROUP,
    HasOperationsAccess,
    IsOperationsAdmin,
    ReadOnlyForOfficers,
    operations_access,
)


class OperationsPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


def _param(request, key: str) -> str:
    return str(request.query_params.get(key) or "").strip()


def _raise(exc: services.OperationsError):
    if isinstance(exc, services.OperationsPermissionError):
        raise PermissionDenied(str(exc)) from exc
    raise exc  # Rendered by config.exceptions: 400, or 409 for workflow-state errors.


class OperationsMeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        access = operations_access(request.user)
        user = request.user
        return Response({
            "access": access,
            "user": {"id": str(user.id), "full_name": user.full_name, "role": user.role,
                     "district": user.district, "province": user.province},
            "capabilities": {
                "manage_directory": access == ACCESS_ADMIN,
                "assign_drivers": access == ACCESS_ADMIN,
                "manage_officer_access": access == ACCESS_ADMIN,
                "create_requests": access is not None,
                "upload_documents": access is not None,
                "record_consent": access is not None,
                "record_readings": access is not None,
            },
        })


class DashboardView(APIView):
    permission_classes = [IsAuthenticated, HasOperationsAccess]

    def get(self, request):
        return Response(services.dashboard(request.user))


class TransporterViewSet(viewsets.ModelViewSet):
    serializer_class = TransporterSerializer
    permission_classes = [IsAuthenticated, ReadOnlyForOfficers]
    pagination_class = OperationsPagination
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = Transporter.objects.annotate(driver_count=Count("drivers")).order_by("name")
        r = self.request
        if search := _param(r, "search"):
            qs = qs.filter(Q(name__icontains=search) | Q(contact_name__icontains=search)
                           | Q(phone_number__icontains=search) | Q(registration_number__icontains=search))
        if province := _param(r, "province"):
            qs = qs.filter(province__iexact=province)
        if district := _param(r, "district"):
            qs = qs.filter(Q(district__iexact=district) | Q(service_area__icontains=district))
        if kind := _param(r, "kind"):
            qs = qs.filter(kind=kind)
        if _param(r, "cold_chain") == "true":
            qs = qs.filter(offers_cold_chain=True)
        if (active := _param(r, "is_active")) in ("true", "false"):
            qs = qs.filter(is_active=active == "true")
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class DriverViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Users with the driver role. Accounts are created at POST /api/v1/auth/users/create/ (role=driver)."""

    serializer_class = DriverRecordSerializer
    permission_classes = [IsAuthenticated, ReadOnlyForOfficers]
    pagination_class = OperationsPagination

    def get_queryset(self):
        qs = User.objects.filter(role="driver").select_related("driver_profile__transporter").annotate(
            active_deliveries=Count("assigned_deliveries", filter=Q(assigned_deliveries__status__in=Delivery.ACTIVE_STATUSES))
        ).order_by("full_name")
        r = self.request
        if search := _param(r, "search"):
            qs = qs.filter(Q(full_name__icontains=search) | Q(phone_number__icontains=search)
                           | Q(driver_profile__vehicle_registration__icontains=search)
                           | Q(driver_profile__licence_number__icontains=search))
        if province := _param(r, "province"):
            qs = qs.filter(province__iexact=province)
        if district := _param(r, "district"):
            qs = qs.filter(district__iexact=district)
        if transporter := _param(r, "transporter"):
            qs = qs.filter(driver_profile__transporter_id=transporter)
        if _param(r, "refrigerated") == "true":
            qs = qs.filter(driver_profile__has_refrigeration=True)
        if _param(r, "available") == "true":
            qs = qs.filter(is_active=True).exclude(driver_profile__is_available=False)
        if (active := _param(r, "is_active")) in ("true", "false"):
            qs = qs.filter(is_active=active == "true")
        return qs

    @extend_schema(request=DriverProfileSerializer, responses={200: DriverRecordSerializer})
    @action(detail=True, methods=["put"], permission_classes=[IsAuthenticated, IsOperationsAdmin])
    def profile(self, request, pk=None):
        driver = self.get_object()
        instance = DriverProfile.objects.filter(user=driver).first()
        serializer = DriverProfileSerializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=driver)
        driver.refresh_from_db()
        return Response(DriverRecordSerializer(self.get_queryset().get(pk=driver.pk)).data)


class FarmerRecordViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Farmers the user may arrange deliveries for; officers see their own district."""

    serializer_class = FarmerRecordSerializer
    permission_classes = [IsAuthenticated, HasOperationsAccess]
    pagination_class = OperationsPagination

    def get_queryset(self):
        qs = services.farmers_visible_to(self.request.user).order_by("last_name", "first_name")
        r = self.request
        if search := _param(r, "search"):
            qs = qs.filter(Q(first_name__icontains=search) | Q(last_name__icontains=search)
                           | Q(nrc_number__icontains=search) | Q(phone_number__icontains=search)
                           | Q(farmer_id_display__icontains=search) | Q(village__icontains=search))
        if province := _param(r, "province"):
            qs = qs.filter(Q(province__iexact=province) | Q(camp__district__province__name__iexact=province)
                           | Q(district_ref__province__name__iexact=province))
        if district := _param(r, "district"):
            qs = qs.filter(services.farmer_district_q("", district))
        if (verified := _param(r, "is_verified")) in ("true", "false"):
            qs = qs.filter(is_verified=verified == "true")
        return qs

    @action(detail=True, methods=["get"], url_path="marketplace-deals")
    def marketplace_deals(self, request, pk=None):
        """Responded or completed marketplace inquiries that a delivery can fulfil."""
        farmer = self.get_object()
        deals = ListingInquiry.objects.select_related("listing", "buyer").filter(
            listing__farmer=farmer, offer_price__isnull=True,
            status__in=[ListingInquiry.Status.RESPONDED, ListingInquiry.Status.COMPLETED],
        ).order_by("-created_at")[:50]
        return Response(MarketplaceDealSerializer(deals, many=True).data)


class BuyerRecordViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = BuyerRecordSerializer
    permission_classes = [IsAuthenticated, HasOperationsAccess]
    pagination_class = OperationsPagination

    def get_queryset(self):
        qs = BuyerProfile.objects.select_related("user").filter(user__is_active=True).order_by("-created_at")
        r = self.request
        if search := _param(r, "search"):
            qs = qs.filter(Q(organisation_name__icontains=search) | Q(user__full_name__icontains=search)
                           | Q(user__phone_number__icontains=search) | Q(area__icontains=search))
        if province := _param(r, "province"):
            qs = qs.filter(province__iexact=province)
        if district := _param(r, "district"):
            qs = qs.filter(Q(district_text__iexact=district) | Q(district__name__iexact=district))
        if buyer_type := _param(r, "buyer_type"):
            qs = qs.filter(buyer_type=buyer_type)
        return qs


class OpsDeliveryViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, HasOperationsAccess]
    pagination_class = OperationsPagination
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    serializer_class = DeliveryListSerializer

    def get_queryset(self):
        qs = services.with_alert_prefetch(services.deliveries_visible_to(self.request.user))
        if self.action != "list":
            return qs.prefetch_related("events__actor", "consents__officer", "documents__uploaded_by",
                                       "temperature_readings__recorded_by")
        r = self.request
        if statuses := _param(r, "status"):
            qs = qs.filter(status__in=[s.strip().upper() for s in statuses.split(",")])
        if search := _param(r, "search"):
            qs = qs.filter(Q(reference_code__icontains=search) | Q(produce__icontains=search)
                           | Q(farmer__first_name__icontains=search) | Q(farmer__last_name__icontains=search)
                           | Q(buyer__full_name__icontains=search) | Q(buyer_name__icontains=search)
                           | Q(driver__full_name__icontains=search))
        if province := _param(r, "province"):
            qs = qs.filter(Q(collection_province__iexact=province) | Q(delivery_province__iexact=province))
        if district := _param(r, "district"):
            qs = qs.filter(Q(collection_district__iexact=district) | Q(delivery_district__iexact=district))
        for key, field in (("farmer", "farmer_id"), ("driver", "driver_id"), ("buyer", "buyer_id")):
            if value := _param(r, key):
                qs = qs.filter(**{field: value})
        if date_from := _param(r, "date_from"):
            qs = qs.filter(preferred_date__gte=date_from)
        if date_to := _param(r, "date_to"):
            qs = qs.filter(preferred_date__lte=date_to)
        if _param(r, "cold_chain") == "true":
            qs = qs.filter(cold_chain_required=True)
        ordering = _param(r, "ordering")
        if ordering in ("preferred_date", "-preferred_date", "created_at", "-created_at"):
            return qs.order_by(ordering, "-created_at")
        return qs.order_by("-created_at")

    def list(self, request, *args, **kwargs):
        if _param(request, "attention") == "true":
            items = [d for d in self.get_queryset()[:500] if services.delivery_alerts(d)]
            page = self.paginate_queryset(items)
            return self.get_paginated_response(DeliveryListSerializer(page, many=True).data)
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        return Response(DeliveryDetailSerializer(self.get_object(), context={"request": request}).data)

    def _detail(self, delivery, code=status.HTTP_200_OK):
        self.action = "retrieve"
        fresh = self.get_queryset().get(pk=delivery.pk)
        return Response(DeliveryDetailSerializer(fresh, context={"request": self.request}).data, status=code)

    @extend_schema(request=DeliveryCreateSerializer, responses={201: DeliveryDetailSerializer})
    def create(self, request):
        serializer = DeliveryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        consent = data.pop("consent", None)
        try:
            delivery = services.create_delivery(user=request.user, data=data, consent=consent)
        except services.OperationsError as exc:
            _raise(exc)
        return self._detail(delivery, status.HTTP_201_CREATED)

    @extend_schema(request=DeliveryUpdateSerializer, responses={200: DeliveryDetailSerializer})
    def partial_update(self, request, pk=None):
        delivery = self.get_object()
        serializer = DeliveryUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            delivery = services.update_delivery(delivery, user=request.user, data=dict(serializer.validated_data))
        except services.OperationsError as exc:
            _raise(exc)
        return self._detail(delivery)

    @extend_schema(request=AssignSerializer, responses={200: DeliveryDetailSerializer})
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        delivery = self.get_object()
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            delivery = services.assign_driver(delivery, user=request.user, **serializer.validated_data)
        except services.OperationsError as exc:
            _raise(exc)
        return self._detail(delivery)

    @extend_schema(request=TransitionSerializer, responses={200: DeliveryDetailSerializer})
    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        delivery = self.get_object()
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            delivery = services.transition(delivery, user=request.user, **serializer.validated_data)
        except services.OperationsError as exc:
            _raise(exc)
        return self._detail(delivery)

    @extend_schema(request=DocumentUploadSerializer, responses={201: OpsDocumentSerializer})
    @action(detail=True, methods=["get", "post"])
    def documents(self, request, pk=None):
        delivery = self.get_object()
        if request.method == "GET":
            return Response(OpsDocumentSerializer(delivery.documents.select_related("uploaded_by"), many=True).data)
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("acknowledge_copy_only")
        try:
            document = services.upload_document(delivery, user=request.user, uploaded_file=data.pop("file"), **data)
        except services.OperationsError as exc:
            _raise(exc)
        return Response(OpsDocumentSerializer(document).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ColdChainSerializer, responses={200: DeliveryDetailSerializer})
    @action(detail=True, methods=["put"], url_path="cold-chain")
    def cold_chain(self, request, pk=None):
        delivery = self.get_object()
        serializer = ColdChainSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            delivery = services.set_cold_chain(delivery, user=request.user, data=dict(serializer.validated_data))
        except services.OperationsError as exc:
            _raise(exc)
        return self._detail(delivery)

    @extend_schema(request=TemperatureReadingSerializer, responses={201: TemperatureReadingSerializer})
    @action(detail=True, methods=["get", "post"])
    def readings(self, request, pk=None):
        delivery = self.get_object()
        if request.method == "GET":
            return Response(TemperatureReadingSerializer(delivery.temperature_readings.select_related("recorded_by", "delivery"), many=True).data)
        serializer = TemperatureReadingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            reading = services.add_reading(delivery, user=request.user, **serializer.validated_data)
        except services.OperationsError as exc:
            _raise(exc)
        return Response(TemperatureReadingSerializer(reading).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ConsentInputSerializer, responses={201: FarmerConsentSerializer})
    @action(detail=True, methods=["get", "post"])
    def consents(self, request, pk=None):
        delivery = self.get_object()
        if request.method == "GET":
            return Response(FarmerConsentSerializer(delivery.consents.select_related("officer", "sms_confirmation"), many=True).data)
        serializer = ConsentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            consent = services.record_consent(delivery=delivery, user=request.user, **serializer.validated_data)
        except services.OperationsError as exc:
            _raise(exc)
        return Response(FarmerConsentSerializer(consent).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def audit(self, request, pk=None):
        """Field-level change history (django-auditlog) of the delivery and its records."""
        delivery = self.get_object()
        related = {
            Delivery: [delivery.pk],
            DeliveryDocument: list(delivery.documents.values_list("pk", flat=True)),
            TemperatureReading: list(delivery.temperature_readings.values_list("pk", flat=True)),
            FarmerConsent: list(delivery.consents.values_list("pk", flat=True)),
        }
        query = Q(pk__in=[])
        for model, ids in related.items():
            if ids:
                query |= Q(content_type=ContentType.objects.get_for_model(model), object_pk__in=[str(i) for i in ids])
        entries = LogEntry.objects.select_related("actor", "content_type").filter(query).order_by("-timestamp")[:200]
        return Response([
            {
                "id": e.pk, "timestamp": e.timestamp, "actor_name": getattr(e.actor, "full_name", None) or "System",
                "action": e.get_action_display(), "object_type": e.content_type.model if e.content_type else "",
                "object_repr": e.object_repr, "changes": e.changes_dict,
            }
            for e in entries
        ])


class OpsDocumentDownloadView(APIView):
    """Stream a POD or PRCN copy. `?disposition=inline` lets the browser preview it."""

    permission_classes = [IsAuthenticated, HasOperationsAccess]

    def get(self, request, pk):
        document = get_object_or_404(
            DeliveryDocument.objects.filter(delivery__in=services.deliveries_visible_to(request.user)), pk=pk
        )
        inline = _param(request, "disposition") == "inline"
        content_type = document.content_type
        if not content_type:  # older uploads from the app carry no metadata
            with document.file.open("rb") as handle:
                content_type = services.sniff_document_type(handle.read(8)) or "application/octet-stream"
        extension = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}.get(content_type, "bin")
        filename = document.original_filename or f"{document.kind}-{document.reference or document.id}.{extension}"
        log_audit_event("delivery_document_accessed", document_id=document.id, user_id=request.user.id, inline=inline)
        response = FileResponse(document.file.open("rb"), content_type=content_type, as_attachment=not inline, filename=filename)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox"
        return response


class OfficerAccessView(APIView):
    """Administrators list extension officers and grant or revoke operations access."""

    permission_classes = [IsAuthenticated, IsOperationsAdmin]

    def get(self, request):
        officers = User.objects.filter(role="camp_extension_officer", is_active=True).order_by("full_name")
        if search := _param(request, "search"):
            officers = officers.filter(Q(full_name__icontains=search) | Q(email__icontains=search) | Q(district__icontains=search))
        granted = set(User.objects.filter(groups__name=OPERATIONS_OFFICER_GROUP).values_list("id", flat=True))
        return Response([
            {"id": str(o.id), "full_name": o.full_name, "email": o.email, "district": o.district,
             "province": o.province, "has_access": o.id in granted}
            for o in officers[:200]
        ])

    def post(self, request):
        user_id, grant = request.data.get("user_id"), request.data.get("grant")
        if not user_id or not isinstance(grant, bool):
            raise ValidationError({"detail": "Send user_id and grant (true or false)."})
        officer = get_object_or_404(User, pk=user_id, role="camp_extension_officer")
        group, _ = Group.objects.get_or_create(name=OPERATIONS_OFFICER_GROUP)
        (officer.groups.add if grant else officer.groups.remove)(group)
        log_audit_event("operations_access_changed", officer_id=officer.id, granted=grant, changed_by=request.user.id)
        return Response({"id": str(officer.id), "has_access": grant})
