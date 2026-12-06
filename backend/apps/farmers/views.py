"""Farmer API views."""

from decimal import Decimal
from importlib import import_module
import re
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.timezone import now

from django.core.cache import cache

from rest_framework import generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

api_utils = import_module("utils.api")
log_audit_event = import_module("utils.audit").log_audit_event
UserCreationService = import_module("apps.authentication.services").UserCreationService

from .models import Camp, Cooperative, District, Farmer, FarmerNominee, Province
from .serializers import (
    CampSerializer,
    DistrictSerializer,
    FarmerDetailSerializer,
    FarmerListSerializer,
    FarmerNomineeSerializer,
    FarmerPhotoConfirmSerializer,
    FarmerProfileFullSerializer,
    PresignedUploadURLSerializer,
    ProvinceSerializer,
)
from .services import (
    DuplicateActiveFarmerError,
    AlreadyVerifiedError,
    ExpiredFarmerQRTokenError,
    FarmerRestorableError,
    FarmerService,
    InvalidFarmerQRTokenError,
    InvalidNRCError,
    ZIAMISConnectionError,
    ZIAMISValidationError,
    _defer_farmer_gps,
)
from .district_services import DistrictDashboardService
from apps.authentication.services import OfflineCodeService
from apps.core.exceptions import ZIAMISConnectionError, ZIAMISValidationError
from apps.notifications.services import SMSService
from utils.domain_errors import ResourceNotFoundError


class FarmerViewSet(viewsets.ModelViewSet):
    """Farmer CRUD + verification + direct R2 photo upload flow."""

    queryset = Farmer.objects.all()
    permission_classes = [IsAuthenticated]

    SERIALIZER_BY_ACTION = {
        "list": FarmerListSerializer,
    }

    @staticmethod
    def _query_param(request, key: str):
        value = request.query_params.get(key)
        return value.strip() if isinstance(value, str) and value.strip() else None

    @staticmethod
    def _translate_service_error(exc: Exception) -> PermissionDenied:
        return PermissionDenied(str(exc))

    @staticmethod
    def _permission_class(name: str):
        permissions_module = import_module("apps.authentication.permissions")
        return getattr(permissions_module, name)

    def get_permissions(self):
        match self.action:
            case "create" | "photo_upload_url" | "confirm_photo":
                return [
                    IsAuthenticated(),
                    self._permission_class("IsFieldStaff")(),
                ]
            case "verify" | "reject" | "bulk_reject":
                return [
                    IsAuthenticated(),
                    self._permission_class("IsFieldStaff")(),
                ]
            case "verify_qr":
                return [
                    IsAuthenticated(),
                    self._permission_class("IsFieldStaff")(),
                ]
            case "soft_delete":
                return [IsAuthenticated(), self._permission_class("IsSystemAdmin")()]
            case "list" | "retrieve" | "activity_timeline" | "qr_code" | "send_offline_code":
                return [IsAuthenticated()]
            case (
                "my_dashboard"
                | "my_profile"
                | "my_payments"
                | "my_market_prices"
                | "my_cooperative"
                | "my_cooperative_payment_report"
                | "my_photo_upload_url"
                | "my_photo"
                | "my_biometric_enroll"
            ):
                return [
                    IsAuthenticated(),
                    self._permission_class("IsVerifiedFarmer")(),
                ]
            case "dao_details":
                return [
                    IsAuthenticated(),
                    self._permission_class("IsFieldStaff")(),
                ]
            case "check_nrc":
                return [AllowAny()]
            case _:
                return [IsAuthenticated(), self._permission_class("IsSystemAdmin")()]

    def _is_farmer_qr_owner(self, farmer: Farmer) -> bool:
        return getattr(farmer, "user_id", None) == getattr(
            self.request.user, "id", None
        )

    def _is_platform_staff(self) -> bool:
        permission = self._permission_class("IsPlatformStaff")()
        return permission.has_permission(self.request, self)

    def _get_farmer_for_qr_code(self, pk):
        try:
            return _defer_farmer_gps(
                Farmer.objects.select_related("user", "camp", "camp__district").filter(
                    pk=pk, is_deleted=False
                )
            ).get()
        except Farmer.DoesNotExist as exc:
            raise ValidationError("Farmer not found.") from exc

    @action(detail=True, methods=["get"], url_path="qr-code")
    def qr_code(self, request, pk=None):
        farmer = self._get_farmer_for_qr_code(pk)
        if not (self._is_platform_staff() or self._is_farmer_qr_owner(farmer)):
            raise PermissionDenied(
                "You do not have permission to access this farmer QR card."
            )

        image_bytes = FarmerService.generate_qr_code(farmer.id)
        response = HttpResponse(image_bytes, content_type="image/png")
        response["Cache-Control"] = "private, max-age=3600"
        response["Content-Disposition"] = (
            f'inline; filename="farmer-qr-{farmer.id}.png"'
        )
        return response

    def get_queryset(self):
        queryset = _defer_farmer_gps(
            Farmer.objects.select_related(
                "registered_by",
                "verified_by",
                "camp",
                "camp__district",
                "camp__district__province",
            )
        )
        user = self.request.user
        role = getattr(user, "role", None)
        if role == "farmer_cooperative_leader" or role == "cooperative_leader":
            led = Cooperative.objects.filter(leader_user=user).first()
            if led:
                queryset = queryset.filter(Q(cooperative=led) | Q(user=user))
            else:
                queryset = queryset.filter(user=user)
        elif role not in self._permission_class("IsFieldStaff").allowed_roles:
            # Farmers, buyers and any other non-staff role only see their own profile.
            queryset = queryset.filter(user=user)

        district = self._query_param(self.request, "district")
        camp = self._query_param(self.request, "camp")
        if district:
            queryset = queryset.filter(
                Q(district_text__iexact=district)
                | Q(district_ref__name__iexact=district)
                | Q(camp__district__name__iexact=district)
            )
        if camp:
            queryset = queryset.filter(
                Q(camp_extension__iexact=camp) | Q(camp__name__iexact=camp)
            )

        search = self._query_param(self.request, "search")
        if search:
            queryset = queryset.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(nrc_number__icontains=search)
                | Q(camp_extension__icontains=search)
                | Q(camp__name__icontains=search)
                | Q(user__full_name__icontains=search)
                | Q(user__email__icontains=search)
                | Q(id__icontains=search)
            )
        return queryset

    def get_serializer_class(self):
        if self.action in self.SERIALIZER_BY_ACTION:
            return self.SERIALIZER_BY_ACTION[self.action]
            
        role = getattr(self.request.user, "role", None)
        if role in {"farmer", "camp_extension_officer", "moderator", "system_admin"}:
            return FarmerProfileFullSerializer

        return FarmerDetailSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            farmer = FarmerService.register_farmer(
                serializer.validated_data, registered_by=self.request.user
            )
        except DuplicateActiveFarmerError as exc:
            raise self._translate_service_error(exc) from exc
        except FarmerRestorableError as exc:
            raise self._translate_service_error(exc) from exc
        except InvalidNRCError as exc:
            raise self._translate_service_error(exc) from exc
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        response_serializer = self.get_serializer(farmer)
        payload = dict(response_serializer.data)
        warnings = list(getattr(farmer, "_registration_warnings", []) or [])
        gps_validation = getattr(farmer, "_gps_validation", None)
        if warnings:
            payload["warnings"] = warnings
        if gps_validation:
            payload["gps_validation"] = gps_validation
        headers = self.get_success_headers(response_serializer.data)
        return Response(payload, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        try:
            farmer = FarmerService.register_farmer(
                serializer.validated_data, registered_by=self.request.user
            )
            serializer.instance = farmer
        except DuplicateActiveFarmerError as exc:
            raise self._translate_service_error(exc) from exc
        except FarmerRestorableError as exc:
            raise self._translate_service_error(exc) from exc
        except InvalidNRCError as exc:
            raise self._translate_service_error(exc) from exc

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        try:
            farmer = FarmerService.verify_farmer(pk, officer=request.user)
        except AlreadyVerifiedError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc

        return api_utils.data_response(
            {
                "farmer_id": farmer.id,
                "full_name": farmer.full_name,
                "is_verified": True,
                "verified_at": farmer.verified_at,
                "user_account_created": bool(
                    getattr(farmer, "_user_account_created", False)
                ),
                "sms_sent": bool(getattr(farmer, "_sms_sent", False)),
            },
            status.HTTP_200_OK,
        )

    @staticmethod
    def _can_issue_farmer_offline_code(user) -> bool:
        return getattr(user, "role", None) in {
            "camp_extension_officer",
            "moderator",
            "system_admin",
        }

    @staticmethod
    def _can_issue_code_for_farmer(user, farmer: Farmer) -> bool:
        role = getattr(user, "role", None)
        if role in {"system_admin", "moderator"}:
            return True

        if role == "camp_extension_officer":
            user_camp_id = getattr(user, "camp_id", None)
            if user_camp_id and farmer.camp_id:
                return str(user_camp_id) == str(farmer.camp_id)
            user_camp = str(getattr(user, "camp_extension", "") or "").strip().lower()
            return bool(user_camp and user_camp == farmer.camp_name.lower())

        return False

    @action(detail=True, methods=["post"], url_path="offline-code/send")
    def send_offline_code(self, request, pk=None):
        if not self._can_issue_farmer_offline_code(request.user):
            raise PermissionDenied("You cannot issue offline login codes for farmers.")

        farmer = get_object_or_404(
            _defer_farmer_gps(
                Farmer.objects.select_related("user").filter(pk=pk, is_deleted=False)
            )
        )
        if not farmer.user_id:
            raise ValidationError(
                "This farmer does not have an active login account yet. Verify the farmer before issuing an offline code."
            )
        if not self._can_issue_code_for_farmer(request.user, farmer):
            raise PermissionDenied("You can only issue offline codes for farmers in your assigned area.")

        codes = OfflineCodeService.generate_codes(farmer.user, count=1)
        code = codes[0] if codes else ""
        if not code:
            raise ValidationError("Unable to generate an offline code for this farmer.")

        message = (
            f"Your Ulimi Connect offline login code is {code}. "
            "Use it with your NRC in the Farmer app. It expires after first use."
        )
        sms_log = SMSService.send(farmer.phone_number, message)
        log_audit_event(
            "FARMER_OFFLINE_CODE_SENT",
            actor_id=request.user.id,
            farmer_id=farmer.id,
            farmer_user_id=farmer.user_id,
            sms_status=getattr(sms_log, "status", None),
        )

        return api_utils.data_response(
            {
                "farmer_id": farmer.id,
                "full_name": farmer.full_name,
                "phone_number": farmer.phone_number,
                "code": code,
                "sms_status": getattr(sms_log, "status", None),
                "expires_at": farmer.user.offline_codes.filter(code=code).values_list("expires_at", flat=True).first(),
            },
            status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Rejection reason is required."})

        try:
            farmer = FarmerService.reject_farmer(
                pk, rejected_by=request.user, reason=reason
            )
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc

        return api_utils.data_response(
            {
                "farmer_id": farmer.id,
                "full_name": farmer.full_name,
                "verification_status": farmer.verification_status,
                "rejection_reason": farmer.rejection_reason,
                "sms_sent": bool(getattr(farmer, "_sms_sent", False)),
            },
            status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="photo-upload-url")
    def photo_upload_url(self, request, pk=None):
        payload = FarmerService.get_presigned_photo_upload_url(pk)
        return api_utils.data_response(
            PresignedUploadURLSerializer(payload).data, status.HTTP_200_OK
        )

    @action(detail=False, methods=["get"], url_path="photo-upload-url")
    def my_photo_upload_url(self, request):
        if getattr(request.user, "role", None) != "farmer":
            raise PermissionDenied("Only farmers can request their photo upload URL.")
        try:
            farmer = _defer_farmer_gps(
                Farmer.objects.filter(user=request.user)
            ).get()
        except Farmer.DoesNotExist:
            return api_utils.detail_response("Farmer profile not found.", status.HTTP_404_NOT_FOUND)
            
        payload = FarmerService.get_presigned_photo_upload_url(farmer.id, request)
        storage = FarmerService._storage()
        photo_url = storage.get_public_url(payload["key"]) if hasattr(storage, "get_public_url") else ""
        
        return api_utils.data_response(
            {
                "upload_url": payload["upload_url"],
                "photo_url": photo_url
            }, 
            status.HTTP_200_OK
        )

    @action(detail=False, methods=["get", "post", "delete"], url_path="me/photo")
    def my_photo(self, request):
        if getattr(request.user, "role", None) != "farmer":
            raise PermissionDenied("Only farmers can manage their own photo.")
        try:
            farmer = _defer_farmer_gps(Farmer.objects.filter(user=request.user)).get()
        except Farmer.DoesNotExist:
            return api_utils.detail_response("Farmer profile not found.", status.HTTP_404_NOT_FOUND)

        if request.method == "POST":
            farmer = FarmerService.confirm_photo_upload(farmer.id)
        elif request.method == "DELETE":
            if farmer.photo_r2_key:
                FarmerService._storage().delete_file(farmer.photo_r2_key)
            farmer.photo_url = ""
            farmer.photo_r2_key = ""
            farmer.save(update_fields=["photo_url", "photo_r2_key", "updated_at"])

        return api_utils.data_response(
            {
                "has_photo": bool(farmer.photo_url or farmer.photo_r2_key),
                "photo_url": farmer.photo_url or "",
                "photo_r2_key": farmer.photo_r2_key or "",
            },
            status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="bulk-reject")
    def bulk_reject(self, request):
        ids = request.data.get("ids", [])
        reason = str(request.data.get("reason") or "").strip()
        if not ids or not isinstance(ids, list):
            raise ValidationError({"ids": "A list of farmer IDs is required."})
        if not reason:
            raise ValidationError({"reason": "Rejection reason is required."})
        results = []
        for farmer_id in ids:
            try:
                farmer = FarmerService.reject_farmer(
                    farmer_id, rejected_by=request.user, reason=reason
                )
                results.append({"farmer_id": str(farmer.id), "status": "rejected"})
            except Exception as exc:
                results.append(
                    {"farmer_id": str(farmer_id), "status": "error", "detail": str(exc)}
                )
        return api_utils.data_response({"results": results}, status.HTTP_200_OK)

    @action(detail=True, methods=["get"], url_path="activity-timeline")
    def activity_timeline(self, request, pk=None):
        farmer = self.get_object()
        try:
            limit = min(int(request.query_params.get("limit") or "50"), 200)
        except ValueError:
            limit = 50
        events = FarmerService.build_farmer_activity_timeline(farmer.id, limit=limit)
        return api_utils.data_response({"farmer_id": str(farmer.id), "events": events})

    @action(detail=True, methods=["post"], url_path="confirm-photo")
    def confirm_photo(self, request, pk=None):
        farmer = FarmerService.confirm_photo_upload(pk)
        return api_utils.data_response(
            FarmerPhotoConfirmSerializer(farmer).data, status.HTTP_200_OK
        )

    @action(detail=True, methods=["post"])
    def soft_delete(self, request, pk=None):
        FarmerService.soft_delete(pk, deleted_by=request.user)
        return api_utils.no_content_response()

    @action(detail=False, methods=["get"], url_path="me/dashboard")
    def my_dashboard(self, request):
        try:
            payload = FarmerService.build_portal_session(request.user)
        except ObjectDoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found for the authenticated user.",
                status.HTTP_404_NOT_FOUND,
            )

        return api_utils.data_response(payload, status.HTTP_200_OK)

    @action(detail=False, methods=["get", "patch"], url_path="me/profile")
    def my_profile(self, request):
        if request.method == "PATCH":
            try:
                payload = FarmerService.update_profile_payload(
                    request.user, request.data
                )
            except ObjectDoesNotExist:
                return api_utils.detail_response(
                    "Farmer profile not found for the authenticated user.",
                    status.HTTP_404_NOT_FOUND,
                )
            except (InvalidNRCError, ValueError) as exc:
                raise ValidationError(str(exc)) from exc

            return api_utils.data_response(payload, status.HTTP_200_OK)

        try:
            payload = FarmerService.build_profile_payload(request.user)
        except ObjectDoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found for the authenticated user.",
                status.HTTP_404_NOT_FOUND,
            )

        return api_utils.data_response(payload, status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="me/payments")
    def my_payments(self, request):
        try:
            payload = FarmerService.build_payments_payload(request.user)
        except ObjectDoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found for the authenticated user.",
                status.HTTP_404_NOT_FOUND,
            )

        return api_utils.data_response(payload, status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="me/cooperative")
    def my_cooperative(self, request):
        """Return cooperative info + member list for the logged-in farmer."""
        try:
            farmer = _defer_farmer_gps(
                Farmer.objects.select_related("cooperative").filter(user=request.user)
            ).get()
        except Farmer.DoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found.", status.HTTP_404_NOT_FOUND
            )

        coop = farmer.cooperative
        if coop is None:
            return api_utils.data_response(
                {
                    "cooperative": None,
                    "members": [],
                    "stats": {"total": 0, "verified": 0, "pending": 0},
                },
                status.HTTP_200_OK,
            )

        members_qs = _defer_farmer_gps(
            Farmer.objects.filter(cooperative=coop)
            .select_related("user")
            .order_by("first_name", "last_name")
        )
        members = []
        verified_count = 0
        pending_count = 0
        for m in members_qs:
            is_verified = m.is_verified
            if is_verified:
                verified_count += 1
            else:
                pending_count += 1
            members.append(
                {
                    "id": str(m.id),
                    "name": m.full_name,
                    "initials": FarmerService._avatar_initials(m),
                    "nrc": m.nrc_number or "",
                    "verificationStatus": "VERIFIED" if is_verified else "PENDING",
                    "primaryCrop": m.primary_crop or "—",
                }
            )

        leader_name = ""
        if coop.leader:
            leader_name = coop.leader.full_name

        return api_utils.data_response(
            {
                "cooperative": {
                    "id": str(coop.id),
                    "name": coop.name,
                    "registrationNumber": coop.registration_number,
                    "leaderName": leader_name,
                    "district": coop.district.name if coop.district else "",
                },
                "members": members,
                "stats": {
                    "total": len(members),
                    "verified": verified_count,
                    "pending": pending_count,
                },
            },
            status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"], url_path="me/cooperative/payment-report")
    def my_cooperative_payment_report(self, request):
        """Return cooperative group payment report for the logged-in farmer."""
        try:
            farmer = _defer_farmer_gps(
                Farmer.objects.select_related(
                    "cooperative", "cooperative__district"
                ).filter(user=request.user)
            ).get()
        except Farmer.DoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found.", status.HTTP_404_NOT_FOUND
            )

        coop = farmer.cooperative
        if coop is None:
            return api_utils.data_response(
                {
                    "cooperative": None,
                    "stats": {},
                    "payments": [],
                },
                status.HTTP_200_OK,
            )

        members_qs = _defer_farmer_gps(
            Farmer.objects.filter(cooperative=coop)
            .prefetch_related("payments", "listings")
            .order_by("first_name", "last_name")
        )
        payment_rows = []
        total_listings = 0
        total_paid = Decimal("0")

        for m in members_qs:
            listing_count = m.listings.count()
            pay_sum = sum(p.amount for p in m.payments.all())
            latest_pay = m.payments.order_by("-created_at").first()
            pay_status = (
                "Paid"
                if latest_pay and latest_pay.status in ("completed", "COMPLETED")
                else "Pending"
            )
            pay_method = latest_pay.get_provider_display() if latest_pay else "—"

            total_listings += listing_count
            total_paid += pay_sum

            payment_rows.append(
                {
                    "name": m.full_name,
                    "listings": listing_count,
                    "amountZmw": f"{pay_sum:,.0f}",
                    "method": pay_method,
                    "status": pay_status,
                }
            )

        leader_name = coop.leader.full_name if coop.leader else ""

        return api_utils.data_response(
            {
                "cooperative": {
                    "name": coop.name,
                    "registrationNumber": coop.registration_number,
                    "leaderName": leader_name,
                },
                "generatedDate": now().strftime("%d %B %Y"),
                "stats": {
                    "members": len(payment_rows),
                    "totalListings": total_listings,
                    "totalPaymentsZmw": f"ZMW {total_paid:,.0f}",
                },
                "payments": payment_rows,
            },
            status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"], url_path="me/market-prices")
    def my_market_prices(self, request):
        try:
            payload = FarmerService.build_market_prices_payload(request.user)
        except ObjectDoesNotExist:
            return api_utils.detail_response(
                "Farmer profile not found for the authenticated user.",
                status.HTTP_404_NOT_FOUND,
            )

        return api_utils.data_response(payload, status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="verify-qr")
    def verify_qr(self, request):
        qr_data = str(request.data.get("qr_data") or "").strip()
        if not qr_data:
            raise ValidationError("qr_data is required")

        candidate_farmer = FarmerService.get_qr_scan_candidate(qr_data)
        remote_addr = request.META.get("REMOTE_ADDR")
        remote_port = request.META.get("REMOTE_PORT")

        try:
            payload = FarmerService.verify_qr_code(qr_data)
            FarmerService.log_qr_scan_attempt(
                qr_data=qr_data,
                actor=request.user,
                farmer=candidate_farmer,
                success=True,
                detail="QR verification succeeded.",
                remote_addr=remote_addr,
                remote_port=int(remote_port)
                if str(remote_port or "").isdigit()
                else None,
            )
        except ExpiredFarmerQRTokenError as exc:
            FarmerService.log_qr_scan_attempt(
                qr_data=qr_data,
                actor=request.user,
                farmer=candidate_farmer,
                success=False,
                detail=str(exc),
                remote_addr=remote_addr,
                remote_port=int(remote_port)
                if str(remote_port or "").isdigit()
                else None,
            )
            return api_utils.detail_response(str(exc), status.HTTP_410_GONE)
        except InvalidFarmerQRTokenError as exc:
            FarmerService.log_qr_scan_attempt(
                qr_data=qr_data,
                actor=request.user,
                farmer=candidate_farmer,
                success=False,
                detail=str(exc),
                remote_addr=remote_addr,
                remote_port=int(remote_port)
                if str(remote_port or "").isdigit()
                else None,
            )
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        except (ObjectDoesNotExist, ResourceNotFoundError):
            FarmerService.log_qr_scan_attempt(
                qr_data=qr_data,
                actor=request.user,
                farmer=candidate_farmer,
                success=False,
                detail="Farmer not found for QR code.",
                remote_addr=remote_addr,
                remote_port=int(remote_port)
                if str(remote_port or "").isdigit()
                else None,
            )
            return api_utils.detail_response(
                "Farmer not found for QR code.", status.HTTP_404_NOT_FOUND
            )

        return api_utils.data_response(payload, status.HTTP_200_OK)

    @action(detail=True, methods=["get"], url_path="dao-details")
    def dao_details(self, request, pk=None):
        """
        Pull farmer details from the DAO via ZIAMIS for BEO review.

        Permission: IsFieldStaff or IsPlatformStaff
        Returns raw DAO record — does NOT auto-update farmer profile.
        BEO must explicitly call PATCH /farmers/{id}/ after reviewing.
        """
        try:
            result = FarmerService.fetch_dao_details(pk)
        except ZIAMISConnectionError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_502_BAD_GATEWAY)
        except ZIAMISValidationError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        except ResourceNotFoundError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_404_NOT_FOUND)

        return api_utils.data_response(result)

    @action(detail=False, methods=["post"], url_path="check-nrc")
    def check_nrc(self, request):
        nrc_number = str(request.data.get("nrc_number") or "").strip()
        if not nrc_number:
            raise ValidationError({"nrc_number": "NRC number is required."})
            
        exists = Farmer.objects.filter(nrc_number=nrc_number).exists()
        return api_utils.data_response({"exists": exists}, status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="me/biometric/enroll")
    def my_biometric_enroll(self, request):
        """Farmer uploads a 512-dim embedding against own profile."""
        from .biometric_serializers import BiometricEnrollmentSerializer
        from .biometric_service import enroll_farmer

        if getattr(request.user, "role", None) != "farmer":
            raise PermissionDenied("Only farmers can self-enroll biometrics.")

        serializer = BiometricEnrollmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        farmer = _defer_farmer_gps(Farmer.objects.filter(user=request.user)).first()
        if farmer is None:
            return api_utils.detail_response(
                "Farmer profile not found.", status.HTTP_404_NOT_FOUND
            )

        enroll_farmer(farmer, serializer.validated_data["embedding"])
        return api_utils.data_response(
            {"farmer_id": str(farmer.id), "biometric_status": farmer.biometric_status},
            status.HTTP_201_CREATED,
        )

    # ── Facial Biometric endpoints ────────────────────────────────────

    @action(detail=True, methods=["post"], url_path="biometric-enroll")
    def biometric_enroll(self, request, pk=None):
        """Store a 512-dim facial embedding for this farmer."""
        from .biometric_serializers import BiometricEnrollmentSerializer
        from .biometric_service import enroll_farmer

        serializer = BiometricEnrollmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        farmer = self.get_object()
        enroll_farmer(farmer, serializer.validated_data["embedding"])

        return api_utils.data_response(
            {
                "farmer_id": str(farmer.id),
                "biometric_status": farmer.biometric_status,
            },
            status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="biometric-handshake")
    def biometric_handshake(self, request, pk=None):
        """Officer confirms a self-enrolled farmer's facial identity."""
        from .biometric_service import perform_handshake

        farmer = self.get_object()
        try:
            farmer = perform_handshake(farmer, request.user)
        except ValueError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)

        return api_utils.data_response(
            {
                "farmer_id": str(farmer.id),
                "biometric_status": farmer.biometric_status,
            },
            status.HTTP_200_OK,
        )


class BiometricVerifyView(APIView):
    """Standalone endpoint: verify a probe embedding against a farmer by NRC.

    POST /api/v1/biometric/verify/
    Body: { "nrc_number": "123456/12/1", "embedding": [0.1, -0.2, ...] }
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .biometric_serializers import BiometricVerificationSerializer
        from .biometric_service import verify_against_farmer

        serializer = BiometricVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = verify_against_farmer(
            serializer.validated_data["nrc_number"],
            serializer.validated_data["embedding"],
        )
        return api_utils.data_response(result, status.HTTP_200_OK)


class CampDetailView(generics.RetrieveAPIView):
    """GET /locations/camps/{id}/ — detail for signup and directory UIs."""

    queryset = Camp.objects.select_related("district", "district__province")
    serializer_class = CampSerializer
    permission_classes = [AllowAny]
    pagination_class = None


class CampMetadataView(APIView):
    """GET /locations/camps/{id}/metadata/ — hierarchy + placeholders for GIS/CMS fields."""

    permission_classes = [AllowAny]

    def get(self, request, pk):
        camp = get_object_or_404(
            Camp.objects.select_related("district", "district__province"), pk=pk
        )
        district = camp.district
        province = district.province
        clat = camp.approximate_centroid_lat
        clng = camp.approximate_centroid_lng
        payload = {
            "id": str(camp.id),
            "name": camp.name,
            "camp_code": camp.camp_code,
            "district_id": str(district.id),
            "district_name": district.name,
            "province_id": str(province.id),
            "province_name": province.name,
            "district_code": district.code or None,
            "province_code": province.code or None,
            "approximate_centroid_lat": str(clat) if clat is not None else None,
            "approximate_centroid_lng": str(clng) if clng is not None else None,
            "statistics": {
                "population_estimate": None,
                "area_square_km": None,
                "estimated_households": None,
                "notes": (
                    "Population and area aggregates are optional; populate from "
                    "authoritative GIS or census integrations when wired."
                ),
            },
            "services": {"extension_services": [], "market_access": [], "infrastructure_tags": []},
        }
        return Response(payload, status=status.HTTP_200_OK)


class ProvinceListView(generics.ListAPIView):
    """List provinces for location selection."""

    serializer_class = ProvinceSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        return Province.objects.order_by("name")

    def list(self, request, *args, **kwargs):
        refresh = str(request.query_params.get("refresh") or "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        cache_key = "locations:provinces"
        cached = None if refresh else cache.get(cache_key)
        if cached is None:
            cached = ProvinceSerializer(self.get_queryset(), many=True).data
            cache.set(
                cache_key, cached, timeout=FarmerService.LOCATION_CACHE_TTL_SECONDS
            )
        return Response(cached, status=status.HTTP_200_OK)


class DistrictListView(generics.ListAPIView):
    """List districts, optionally filtered by province."""

    serializer_class = DistrictSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        queryset = District.objects.select_related("province").order_by("name")
        province_id = str(self.request.query_params.get("province_id") or "").strip()
        if province_id:
            queryset = queryset.filter(province_id=province_id)
        return queryset

    def list(self, request, *args, **kwargs):
        province_id = str(request.query_params.get("province_id") or "").strip()
        refresh = str(request.query_params.get("refresh") or "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        cache_key = f"locations:districts:{province_id or 'all'}"
        cached = None if refresh else cache.get(cache_key)
        if cached is None:
            cached = DistrictSerializer(self.get_queryset(), many=True).data
            cache.set(
                cache_key, cached, timeout=FarmerService.LOCATION_CACHE_TTL_SECONDS
            )
        return Response(cached, status=status.HTTP_200_OK)


class CampListView(generics.ListAPIView):
    """List camps, optionally filtered by district."""

    serializer_class = CampSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        queryset = Camp.objects.select_related(
            "district", "district__province"
        ).order_by("name")
        district_id = str(self.request.query_params.get("district_id") or "").strip()
        if district_id:
            queryset = queryset.filter(district_id=district_id)
        return queryset

    def list(self, request, *args, **kwargs):
        district_id = str(request.query_params.get("district_id") or "").strip()
        refresh = str(request.query_params.get("refresh") or "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        cache_key = f"locations:camps:{district_id or 'all'}"
        cached = None if refresh else cache.get(cache_key)
        if cached is None:
            cached = CampSerializer(self.get_queryset(), many=True).data
            cache.set(
                cache_key, cached, timeout=FarmerService.LOCATION_CACHE_TTL_SECONDS
            )
        return Response(cached, status=status.HTTP_200_OK)


class DistrictDashboardView(APIView):
    """Aggregated district dashboard payload for district moderators."""

    STATUS_VALUES = {"Open", "Under Review", "Resolved", "Escalated"}

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _permission_class(name: str):
        permissions_module = import_module("apps.authentication.permissions")
        return getattr(permissions_module, name)

    def get_permissions(self):
        return [
            IsAuthenticated(),
            (
                self._permission_class("IsPlatformStaff")
                | self._permission_class("IsCampExtensionOfficer")
                | self._permission_class("IsPlatformStaff")
                | self._permission_class("IsSystemAdmin")
            )(),
        ]

    def get(self, request):
        payload = DistrictDashboardService.build_payload(request.user)
        return api_utils.data_response(payload, status.HTTP_200_OK)

    def post(self, request):
        alert_id = str(request.data.get("alert_id") or "").strip()
        status_value = str(request.data.get("status") or "").strip()

        if not alert_id:
            raise ValidationError({"alert_id": "Alert ID is required."})
        if status_value not in self.STATUS_VALUES:
            raise ValidationError({"status": "Invalid status value."})

        DistrictDashboardService.set_fraud_alert_status(
            request.user, alert_id, status_value
        )
        return api_utils.data_response(
            {"alert_id": alert_id, "status": status_value}, status.HTTP_200_OK
        )


class FarmerNomineeViewSet(viewsets.ModelViewSet):
    """Manage nominees authorised by farmers to hand over produce and collect payments."""

    OFFICIAL_ROLES = {
        "camp_extension_officer",
        "moderator",
        "system_admin",
    }
    queryset = FarmerNominee.objects.select_related(
        "farmer",
        "farmer__user",
        "registered_by",
        "user",
        "farmer_authorized_by",
        "nominee_terms_accepted_by",
    ).all()
    serializer_class = FarmerNomineeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user

        farmer_id = self.request.query_params.get("farmer_id")
        if farmer_id:
            qs = qs.filter(farmer_id=farmer_id)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status__iexact=status_filter)

        role = getattr(user, "role", None)
        if role in {"farmer", "cooperative_leader"}:
            qs = qs.filter(farmer__user=user)
        elif role not in self.OFFICIAL_ROLES:
            qs = qs.filter(farmer__user=user)

        return qs

    @staticmethod
    def _safe_email_from_phone(phone_number: str) -> str:
        digits = re.sub(r"\D+", "", str(phone_number or ""))
        suffix = digits or uuid.uuid4().hex[:10]
        return f"nominee-{suffix}@ulimiconnect.local"

    @staticmethod
    def _has_primary_farmer_profile(user):
        return hasattr(user, "farmer_profile")

    @staticmethod
    def _parse_bool(value, default=False):
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}

    def _ensure_nominee_user(self, nominee):
        if nominee.user_id:
            return nominee.user, ""

        User = get_user_model()
        phone = str(nominee.phone_number or "").strip()
        existing = User.objects.filter(phone_number=phone).first() if phone else None
        if existing:
            if existing.role != "farmer" or self._has_primary_farmer_profile(existing):
                raise ValidationError({"phone_number": "This phone number belongs to a primary account and cannot be linked as a nominee."})
            nominee.user = existing
            nominee.save(update_fields=["user", "updated_at"])
            return existing, ""

        temporary_password = UserCreationService._generate_temporary_password()
        email = self._safe_email_from_phone(phone)
        if User.objects.filter(email__iexact=email).exists():
            email = f"nominee-{uuid.uuid4().hex[:12]}@ulimiconnect.local"
        user = User.objects.create_user(
            email=email,
            full_name=nominee.full_name,
            phone_number=phone,
            role="farmer",
            password=temporary_password,
            is_active=True,
            is_staff=False,
            must_change_password=True,
            created_by=self.request.user,
        )
        nominee.user = user
        nominee.save(update_fields=["user", "updated_at"])
        return user, temporary_password

    def _can_register_for(self, farmer):
        user = self.request.user
        role = getattr(user, "role", None)
        if role in self.OFFICIAL_ROLES:
            return True
        if getattr(farmer, "user", None) == user:
            return True
        return False

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        if not data.get("farmer") and hasattr(request.user, "farmer_profile"):
            data["farmer"] = str(request.user.farmer_profile.id)
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        farmer = serializer.validated_data["farmer"]
        if not self._can_register_for(farmer):
            raise PermissionDenied("You do not have permission to add nominees for this farmer.")

        user = self.request.user
        role = getattr(user, "role", None)
        is_official = role in self.OFFICIAL_ROLES

        instance = serializer.save(
            registered_by=user if is_official else None,
            status=FarmerNominee.Status.PENDING_VERIFICATION,
        )
        if getattr(farmer, "user", None) == user:
            instance.record_farmer_authorization(user)

        _linked_user, temporary_password = self._ensure_nominee_user(instance)
        instance._temporary_password = temporary_password
        log_audit_event(
            "farmer_nominee_registered",
            actor_id=user.id,
            farmer_id=farmer.id,
            nominee_id=instance.id,
            permissions=",".join(instance.permission_summary),
        )

    def perform_update(self, serializer):
        nominee = self.get_object()
        if nominee.status == FarmerNominee.Status.REVOKED:
            raise ValidationError("Revoked nominees cannot be edited.")
        farmer = serializer.validated_data.get("farmer") or nominee.farmer
        if not self._can_register_for(farmer):
            raise PermissionDenied("You do not have permission to update nominees for this farmer.")
        updated = serializer.save(
            status=FarmerNominee.Status.PENDING_VERIFICATION if not nominee.can_activate else nominee.status
        )
        log_audit_event(
            "farmer_nominee_updated",
            actor_id=self.request.user.id,
            farmer_id=updated.farmer_id,
            nominee_id=updated.id,
            permissions=",".join(updated.permission_summary),
        )

    @action(detail=False, methods=["get"], url_path="me")
    def me(self, request):
        nominees = self.queryset.filter(user=request.user, status=FarmerNominee.Status.ACTIVE)
        return api_utils.data_response(
            FarmerNomineeSerializer(nominees, many=True).data,
            status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="record-farmer-authorization")
    def record_farmer_authorization(self, request, pk=None):
        nominee = self.get_object()
        role = getattr(request.user, "role", None)
        is_farmer = getattr(nominee.farmer, "user", None) == request.user
        if not is_farmer and role not in self.OFFICIAL_ROLES:
            raise PermissionDenied("Only the farmer or an authorised officer can record farmer authorization.")

        nominee.record_farmer_authorization(request.user)
        log_audit_event(
            "farmer_nominee_authorized",
            actor_id=request.user.id,
            farmer_id=nominee.farmer_id,
            nominee_id=nominee.id,
        )
        return api_utils.data_response(FarmerNomineeSerializer(nominee).data, status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="record-witnessed-terms")
    def record_witnessed_terms(self, request, pk=None):
        nominee = self.get_object()
        role = getattr(request.user, "role", None)
        if role not in self.OFFICIAL_ROLES:
            raise PermissionDenied("Only authorised officers can record witnessed nominee terms.")

        nominee.record_witnessed_terms(
            request.user,
            terms_version=str(request.data.get("terms_version") or "nominee-v1"),
            identity_verified=self._parse_bool(request.data.get("identity_verified"), True),
        )
        log_audit_event(
            "farmer_nominee_terms_witnessed",
            actor_id=request.user.id,
            farmer_id=nominee.farmer_id,
            nominee_id=nominee.id,
            terms_version=nominee.terms_version,
        )
        return api_utils.data_response(FarmerNomineeSerializer(nominee).data, status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        nominee = self.get_object()
        user = request.user

        role = getattr(user, "role", None)
        is_farmer = getattr(nominee.farmer, "user", None) == user
        if not is_farmer and role not in self.OFFICIAL_ROLES:
            raise PermissionDenied("Only the farmer or authorised officers can activate nominees.")

        try:
            nominee.activate()
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        log_audit_event(
            "farmer_nominee_activated",
            actor_id=user.id,
            farmer_id=nominee.farmer_id,
            nominee_id=nominee.id,
            permissions=",".join(nominee.permission_summary),
        )
        return api_utils.data_response(
            FarmerNomineeSerializer(nominee).data, status.HTTP_200_OK
        )

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        nominee = self.get_object()
        user = request.user

        role = getattr(user, "role", None)
        is_farmer = getattr(nominee.farmer, "user", None) == user
        is_official = role in self.OFFICIAL_ROLES
        if not is_farmer and not is_official:
            raise PermissionDenied("Only the farmer or a platform official can revoke a nominee.")

        nominee.revoke()
        log_audit_event(
            "farmer_nominee_revoked",
            actor_id=user.id,
            farmer_id=nominee.farmer_id,
            nominee_id=nominee.id,
        )
        return api_utils.data_response(
            FarmerNomineeSerializer(nominee).data, status.HTTP_200_OK
        )

    def destroy(self, request, *args, **kwargs):
        nominee = self.get_object()
        user = request.user

        role = getattr(user, "role", None)
        is_farmer = getattr(nominee.farmer, "user", None) == user
        is_official = role in self.OFFICIAL_ROLES
        if not is_farmer and not is_official:
            raise PermissionDenied("Only the farmer or a platform official can delete a nominee history entry.")
        if nominee.status != FarmerNominee.Status.REVOKED:
            raise ValidationError("Only revoked nominees can be deleted from history.")

        nominee_id = nominee.id
        farmer_id = nominee.farmer_id
        nominee.delete()
        log_audit_event(
            "farmer_nominee_deleted",
            actor_id=user.id,
            farmer_id=farmer_id,
            nominee_id=nominee_id,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class FarmerBulkOperationsView(APIView):
    """POST /farmers/bulk-operations/ — dispatch bulk maintenance actions."""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _district_manager():
        return import_module("apps.authentication.permissions").IsPlatformStaff()

    def get_permissions(self):
        return [IsAuthenticated(), self._district_manager()]

    def post(self, request):
        operation = str(request.data.get("operation") or "").strip().lower()
        farmer_ids = request.data.get("ids") or request.data.get("farmer_ids")
        if operation != "reject":
            raise ValidationError(
                {"operation": f'Unsupported operation "{operation}". Supported: reject.'},
            )
        if not farmer_ids or not isinstance(farmer_ids, list):
            raise ValidationError(
                {"ids": "A list of farmer IDs is required (field: ids or farmer_ids)."},
            )
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "Rejection reason is required."})
        results = []
        for farmer_id in farmer_ids:
            try:
                farmer = FarmerService.reject_farmer(
                    farmer_id, rejected_by=request.user, reason=reason
                )
                results.append({"farmer_id": str(farmer.id), "status": "rejected"})
            except Exception as exc:
                results.append(
                    {"farmer_id": str(farmer_id), "status": "error", "detail": str(exc)}
                )
        return api_utils.data_response(
            {"operation": operation, "results": results}, status.HTTP_200_OK
        )
