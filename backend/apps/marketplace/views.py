"""Marketplace API views."""
from __future__ import annotations

from importlib import import_module

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.permissions import (
    FARMER_ROLES,
    PLATFORM_STAFF_ROLES,
    IsBuyer,
    IsPlatformStaff,
)
from apps.authentication.services import OTPService
from apps.farmers.models import CropType, District, Farmer

from . import offers
from .models import BuyerProfile, ListingInquiry, ListingReport, ProduceListing, Rating
from .serializers import (
    AcceptanceSerializer, QuoteSerializer, BuyerProfileSerializer,
    BuyerSignupSerializer,
    InquiryCreateSerializer,
    InquirySerializer,
    ListingCreateSerializer,
    ListingRemoveSerializer,
    ListingReportCreateSerializer,
    ListingReportSerializer,
    ListingSerializer,
    ListingUpdateSerializer,
    RatingCreateSerializer,
    RatingSerializer,
)
from .services import (
    BuyerService,
    InquiryService,
    ListingService,
    MarketplaceError,
    MarketplacePermissionError,
    RatingService,
)

api_utils = import_module("utils.api")
log_audit_event = import_module("utils.audit").log_audit_event


def _raise_api_error(exc: MarketplaceError):
    if isinstance(exc, MarketplacePermissionError):
        raise PermissionDenied(str(exc)) from exc
    raise ValidationError({"detail": str(exc)}) from exc


class ListingViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Produce listings: search for buyers, posting for farmers, takedown for moderators."""

    serializer_class = ListingSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action in {"remove", "restore"}:
            return [IsAuthenticated(), IsPlatformStaff()]
        if self.action == "inquire":
            return [IsAuthenticated(), IsBuyer()]
        return [IsAuthenticated()]

    def _is_staff(self) -> bool:
        return getattr(self.request.user, "role", None) in PLATFORM_STAFF_ROLES

    def get_queryset(self):
        params = self.request.query_params
        if self.action == "list":
            try:
                queryset = ListingService.search(
                    query=params.get("q", ""),
                    province=params.get("province", ""),
                    district=params.get("district", ""),
                    unit=params.get("unit", ""),
                    crop_type_id=params.get("crop_type") or None,
                    min_price=params.get("min_price"),
                    max_price=params.get("max_price"),
                )
            except MarketplaceError as exc:
                _raise_api_error(exc)
            # Staff may review listings in any state, e.g. ?status=REMOVED.
            status_filter = (params.get("status") or "").upper()
            if self._is_staff() and status_filter in ProduceListing.Status.values:
                queryset = ProduceListing.objects.select_related(
                    "farmer", "farmer__user", "crop_type", "district"
                ).filter(status=status_filter)
            return queryset
        return ProduceListing.objects.select_related(
            "farmer", "farmer__user", "crop_type", "district"
        )

    def get_object(self):
        listing = get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])
        user = self.request.user
        owns = listing.farmer.user_id and listing.farmer.user_id == user.id
        if not (listing.is_open or owns or self._is_staff() or listing.created_by_id == user.id):
            # Closed and removed listings are only visible to their owner and to staff.
            has_inquiry = listing.inquiries.filter(buyer=user).exists()
            if not has_inquiry:
                raise PermissionDenied("This listing is no longer available.")
        return listing

    def _farmer_for_create(self, data) -> tuple[Farmer, str]:
        user = self.request.user
        role = getattr(user, "role", None)
        if role in FARMER_ROLES:
            farmer = Farmer.objects.filter(user=user).first()
            if farmer is None:
                raise ValidationError({"detail": "Farmer profile not found for this account."})
            return farmer, ProduceListing.Source.APP
        if role in {"camp_extension_officer", *PLATFORM_STAFF_ROLES}:
            farmer_id = data.get("farmer_id")
            if not farmer_id:
                raise ValidationError({"farmer_id": "Select the farmer this listing is for."})
            farmer = Farmer.objects.filter(pk=farmer_id).first()
            if farmer is None:
                raise ValidationError({"farmer_id": "Farmer not found."})
            return farmer, ProduceListing.Source.OFFICER
        raise PermissionDenied("Only farmers and extension officers can post listings.")

    @extend_schema(request=ListingCreateSerializer, responses={201: ListingSerializer})
    def create(self, request):
        serializer = ListingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        farmer, source = self._farmer_for_create(data)
        crop_type = None
        if data.get("crop_type"):
            crop_type = CropType.objects.filter(pk=data["crop_type"], is_active=True).first()
        try:
            listing = ListingService.create_listing(
                farmer=farmer,
                produce_name=data["produce_name"],
                quantity=data["quantity"],
                unit=data["unit"],
                price_zmw=data["price_zmw"],
                contact_consent=data["share_contact_consent"],
                created_by=request.user,
                source=source,
                description=data.get("description", ""),
                location_note=data.get("location_note", ""),
                crop_type=crop_type,
                available_from=data.get("available_from"), meeting_lat=data.get("meeting_lat"), meeting_lng=data.get("meeting_lng"),
            )
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(
            ListingSerializer(listing, context={"request": request}).data,
            status.HTTP_201_CREATED,
        )

    @extend_schema(request=ListingUpdateSerializer, responses={200: ListingSerializer})
    def partial_update(self, request, pk=None):
        listing = self.get_object()
        serializer = ListingUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            listing = ListingService.update_listing(listing, request.user, **serializer.validated_data)
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(ListingSerializer(listing, context={"request": request}).data)

    @extend_schema(summary="Listings posted by the signed-in farmer, in any state")
    @action(detail=False, methods=["get"])
    def mine(self, request):
        queryset = ProduceListing.objects.select_related("farmer", "farmer__user").filter(
            farmer__user=request.user
        )
        status_filter = (request.query_params.get("status") or "").upper()
        if status_filter in ProduceListing.Status.values:
            queryset = queryset.filter(status=status_filter)
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(
                ListingSerializer(page, many=True, context={"request": request}).data
            )
        return api_utils.data_response(
            ListingSerializer(queryset, many=True, context={"request": request}).data
        )

    def _transition(self, request, operation):
        listing = self.get_object()
        try:
            listing = operation(listing)
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(ListingSerializer(listing, context={"request": request}).data)

    @extend_schema(request=None, responses={200: ListingSerializer})
    @action(detail=True, methods=["post"], url_path="mark-sold")
    def mark_sold(self, request, pk=None):
        return self._transition(request, lambda listing: ListingService.mark_sold(listing, request.user))

    @extend_schema(request=None, responses={200: ListingSerializer})
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        return self._transition(request, lambda listing: ListingService.withdraw(listing, request.user))

    @extend_schema(request=ListingRemoveSerializer, responses={200: ListingSerializer})
    @action(detail=True, methods=["post"])
    def remove(self, request, pk=None):
        serializer = ListingRemoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]
        return self._transition(
            request, lambda listing: ListingService.remove(listing, request.user, reason)
        )

    @extend_schema(request=None, responses={200: ListingSerializer})
    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        return self._transition(request, lambda listing: ListingService.restore(listing, request.user))

    @extend_schema(request=ListingReportCreateSerializer, responses={201: ListingReportSerializer})
    @action(detail=True, methods=["post"])
    def report(self, request, pk=None):
        listing = self.get_object()
        serializer = ListingReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = ListingService.report(
                listing,
                request.user,
                serializer.validated_data["reason"],
                serializer.validated_data.get("details", ""),
            )
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(ListingReportSerializer(report).data, status.HTTP_201_CREATED)

    @extend_schema(
        summary="Contact the farmer about this listing",
        request=InquiryCreateSerializer,
        responses={201: InquirySerializer},
    )
    @action(detail=True, methods=["post"])
    def inquire(self, request, pk=None):
        listing = self.get_object()
        serializer = InquiryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            inquiry = InquiryService.create(
                listing=listing,
                buyer=request.user,
                **serializer.validated_data,
            )
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(
            InquirySerializer(inquiry, context={"request": request}).data,
            status.HTTP_201_CREATED,
        )


class InquiryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Inquiries the signed-in user sent (buyer) or received (farmer)."""

    serializer_class = InquirySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = InquiryService.visible_to(self.request.user)
        status_filter = (self.request.query_params.get("status") or "").upper()
        if status_filter in ListingInquiry.Status.values:
            queryset = queryset.filter(status=status_filter)
        listing_id = self.request.query_params.get("listing")
        if listing_id:
            queryset = queryset.filter(listing_id=listing_id)
        return queryset

    def _transition(self, request, operation):
        inquiry = self.get_object()
        try:
            inquiry = operation(inquiry)
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(InquirySerializer(inquiry, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        serializer = AcceptanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._transition(request, lambda item: offers.accept(item, request.user, serializer.validated_data.get("quote")))

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        return self._transition(request, lambda item: offers.receive(item, request.user))

    @extend_schema(request=None, responses={200: InquirySerializer})
    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        return self._transition(request, lambda inquiry: InquiryService.respond(inquiry, request.user))

    @extend_schema(request=None, responses={200: InquirySerializer})
    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        return self._transition(request, lambda inquiry: InquiryService.decline(inquiry, request.user))

    @extend_schema(request=None, responses={200: InquirySerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._transition(request, lambda inquiry: InquiryService.cancel(inquiry, request.user))

    @extend_schema(
        summary="Farmer confirms the deal happened; unlocks ratings",
        request=None,
        responses={200: InquirySerializer},
    )
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        mark_sold = bool(request.data.get("mark_listing_sold", False))
        return self._transition(
            request,
            lambda inquiry: InquiryService.complete(inquiry, request.user, mark_listing_sold=mark_sold),
        )

    @extend_schema(request=RatingCreateSerializer, responses={201: RatingSerializer})
    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        inquiry = self.get_object()
        serializer = RatingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            rating = RatingService.rate(
                inquiry=inquiry,
                rater=request.user,
                score=serializer.validated_data["score"],
                comment=serializer.validated_data.get("comment", ""),
            )
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(RatingSerializer(rating).data, status.HTTP_201_CREATED)


class RatingViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Visible ratings a user has received: `?user=<uuid>` (defaults to the signed-in user)."""

    serializer_class = RatingSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action == "hide":
            return [IsAuthenticated(), IsPlatformStaff()]
        return [IsAuthenticated()]

    def get_queryset(self):
        if self.action == "hide":
            return Rating.objects.all()
        user_id = self.request.query_params.get("user") or self.request.user.id
        return Rating.objects.select_related("rater").filter(ratee_id=user_id, is_hidden=False)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        user_id = request.query_params.get("user") or request.user.id
        return api_utils.data_response(RatingService.summary_for(user_id))

    @extend_schema(request=ListingRemoveSerializer, responses={200: RatingSerializer})
    @action(detail=True, methods=["post"])
    def hide(self, request, pk=None):
        rating = get_object_or_404(Rating, pk=pk)
        serializer = ListingRemoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            rating = RatingService.hide(rating, request.user, serializer.validated_data["reason"])
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(RatingSerializer(rating).data)


class ListingReportViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Moderation queue: listings that users have flagged."""

    serializer_class = ListingReportSerializer
    permission_classes = [IsAuthenticated, IsPlatformStaff]

    def get_queryset(self):
        queryset = ListingReport.objects.select_related("listing", "reporter")
        status_filter = (self.request.query_params.get("status") or "OPEN").upper()
        if status_filter in ListingReport.Status.values:
            queryset = queryset.filter(status=status_filter)
        return queryset

    @extend_schema(request=None, responses={200: ListingReportSerializer})
    @action(detail=True, methods=["post"])
    def dismiss(self, request, pk=None):
        report = self.get_object()
        try:
            report = ListingService.dismiss_report(report, request.user)
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response(ListingReportSerializer(report).data)


class BuyerSignupView(APIView):
    """POST /api/v1/marketplace/buyers/signup/: public buyer registration.

    The phone number must first be verified through `/auth/signup/otp/request/`
    and `/auth/signup/otp/verify/`, the same OTP steps farmers use.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    @extend_schema(request=BuyerSignupSerializer, responses={201: BuyerProfileSerializer})
    def post(self, request):
        serializer = BuyerSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        phone_number = data["phone_number"]

        if not OTPService.is_signup_phone_verified(phone_number):
            raise ValidationError("Phone number must be verified with OTP before registration.")
        password = OTPService.get_signup_password(phone_number)
        if not password:
            OTPService.clear_signup_session(phone_number)
            raise ValidationError(
                "Your sign-up session expired. Start again to set a password and verify your phone number."
            )

        district = None
        if data.get("district_id"):
            district = District.objects.filter(pk=data["district_id"]).first()
        try:
            profile = BuyerService.register(
                phone_number=phone_number,
                password=password,
                full_name=data["full_name"],
                email=data.get("email") or None,
                buyer_type=data["buyer_type"],
                organisation_name=data.get("organisation_name", ""),
                province=data.get("province", "") or getattr(getattr(district, "province", None), "name", ""),
                district_text=data.get("district", "") or getattr(district, "name", ""),
                district=district,
                area=data.get("area", ""),
                accepts_terms=data["accepts_terms"],
                contact_consent=data["share_contact_consent"],
            )
        except MarketplaceError as exc:
            _raise_api_error(exc)
        OTPService.clear_signup_session(phone_number)
        return api_utils.data_response(BuyerProfileSerializer(profile).data, status.HTTP_201_CREATED)


class BuyerProfileView(APIView):
    """GET/PATCH /api/v1/marketplace/buyers/me/: the signed-in buyer's profile."""

    permission_classes = [IsAuthenticated, IsBuyer]

    def _profile(self, request) -> BuyerProfile:
        return get_object_or_404(BuyerProfile.objects.select_related("user"), user=request.user)

    @extend_schema(responses={200: BuyerProfileSerializer})
    def get(self, request):
        return api_utils.data_response(BuyerProfileSerializer(self._profile(request)).data)

    @extend_schema(request=BuyerProfileSerializer, responses={200: BuyerProfileSerializer})
    def patch(self, request):
        serializer = BuyerProfileSerializer(self._profile(request), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return api_utils.data_response(serializer.data)


class LoadView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            loads = offers.loads(request.user)
        except MarketplaceError as exc:
            _raise_api_error(exc)
        rows = []
        for item in loads.prefetch_related("quotes"):
            listing = item.listing
            own = next((q for q in item.quotes.all() if q.driver_id == request.user.pk), None)
            rows.append({"meeting_lat":listing.meeting_lat, "meeting_lng":listing.meeting_lng, "id": item.pk, "produce": listing.produce_name, "quantity": listing.quantity,
                         "unit": listing.get_unit_display(), "pickup": listing.location_note,
                         "district": listing.district_text, "destination": item.destination,
                         "pickup_date": item.pickup_date, "fee": str(own.fee) if own else None})
        return api_utils.data_response(rows)

    def post(self, request):
        serializer = QuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            quote = offers.quote_load(request.user, data["inquiry"], data["fee"])
        except MarketplaceError as exc:
            _raise_api_error(exc)
        return api_utils.data_response({"id": quote.pk, "fee": str(quote.fee)}, status.HTTP_201_CREATED)
