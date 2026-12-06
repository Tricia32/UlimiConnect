"""Payment API views."""
from importlib import import_module

from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

api_utils = import_module("utils.api")

from .models import PaymentRecord
from .middleware import extract_idempotency_key
from .serializers import PaymentInitiateSerializer, PaymentRecordSerializer
from .services import IdempotencyService, PaymentService
from .webhook_security import WebhookSignatureVerificationMixin
from apps.farmers.district_services import DistrictDashboardService


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """List and retrieve payment records."""

    queryset = PaymentRecord.objects.select_related("farmer").all()
    serializer_class = PaymentRecordSerializer
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _platform_staff_permission():
        return getattr(import_module("apps.authentication.permissions"), "IsPlatformStaff")

    @staticmethod
    def _farmer_model():
        return getattr(import_module("apps.farmers.models"), "Farmer")

    @staticmethod
    def _resolve_listing(listing_id, farmer):
        """Return (listing, error_response) for an optional listing reference."""
        if not listing_id:
            return None, None
        listing_model = getattr(import_module("apps.marketplace.models"), "ProduceListing")
        listing = listing_model.objects.filter(pk=listing_id).first()
        if listing is None:
            return None, api_utils.detail_response("Listing not found.", status.HTTP_400_BAD_REQUEST)
        if listing.farmer_id != farmer.id:
            return None, api_utils.detail_response(
                "Listing belongs to a different farmer.", status.HTTP_400_BAD_REQUEST
            )
        return listing, None

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if getattr(user, "role", None) in {"moderator", "camp_extension_officer"}:
            queryset = DistrictDashboardService._scope_queryset(queryset, user, related_prefix="farmer")
        elif getattr(user, "role", None) not in self._platform_staff_permission().allowed_roles:
            queryset = queryset.filter(farmer__user=user)

        status_filter = request_status = self.request.query_params.get("status")
        if request_status:
            queryset = queryset.filter(status__iexact=status_filter)

        farmer_id = self.request.query_params.get("farmer_id")
        if farmer_id:
            queryset = queryset.filter(farmer_id=farmer_id)

        return queryset

    def get_permissions(self):
        permission_classes = [IsAuthenticated]
        if self.action in {"initiate", "disburse", "authorize", "reject"}:
            permission_classes.append(self._platform_staff_permission())
        return [(p() if callable(p) else p) for p in permission_classes]

    def get_throttles(self):
        if self.action in {"initiate", "disburse"}:
            throttle = ScopedRateThrottle()
            throttle.scope = "payment_initiate"
            return [throttle]
        return super().get_throttles()

    def _verify_lipila_collection(self, request):
        ref = (request.query_params.get("reference") or "").strip()
        if not ref:
            return api_utils.detail_response("Query parameter 'reference' is required.", status.HTTP_400_BAD_REQUEST)

        if not self.get_queryset().filter(
            provider_reference=ref,
            provider__in=[PaymentRecord.Provider.LIPILA, "LENCO"],
        ).exists():
            return api_utils.detail_response("Payment not found.", status.HTTP_404_NOT_FOUND)

        rec, err = PaymentService.verify_lipila_collection(ref)
        if err:
            return api_utils.detail_response(err, status.HTTP_400_BAD_REQUEST)
        return api_utils.data_response(PaymentRecordSerializer(rec).data, status.HTTP_200_OK)

    @extend_schema(
        summary="Verify Lipila collection",
        description="Query Lipila GET /api/v1/collections/check-status?referenceId={reference} and update the local payment. Requires query param 'reference'.",
    )
    @action(detail=False, methods=["get"], url_path="lipila/verify")
    def lipila_verify(self, request):
        return self._verify_lipila_collection(request)

    @extend_schema(
        summary="Verify Lenco collection (legacy alias)",
        description="Legacy alias for Lipila collection verification.",
    )
    @action(detail=False, methods=["get"], url_path="lenco/verify")
    def lenco_verify(self, request):
        return self._verify_lipila_collection(request)

    def _verify_lipila_disbursement(self, request):
        ref = (request.query_params.get("reference") or "").strip()
        if not ref:
            return api_utils.detail_response("Query parameter 'reference' is required.", status.HTTP_400_BAD_REQUEST)

        if not self.get_queryset().filter(
            provider_reference=ref,
            provider__in=[PaymentRecord.Provider.LIPILA, "LENCO"],
        ).exists():
            return api_utils.detail_response("Disbursement not found.", status.HTTP_404_NOT_FOUND)

        rec, err = PaymentService.verify_lipila_disbursement(ref)
        if err:
            return api_utils.detail_response(err, status.HTTP_400_BAD_REQUEST)
        return api_utils.data_response(PaymentRecordSerializer(rec).data, status.HTTP_200_OK)

    @extend_schema(
        summary="Verify Lipila disbursement",
        description="Query Lipila GET /api/v1/disbursements/check-status?referenceId={reference} and update the local payment.",
    )
    @action(detail=False, methods=["get"], url_path="disburse/verify")
    def disburse_verify(self, request):
        return self._verify_lipila_disbursement(request)

    @action(detail=False, methods=["post"])
    def initiate(self, request):
        """POST /api/v1/payments/initiate/: start a new payment.

        An optional listing_id links the payment to the produce listing it
        settles; the listing must belong to the referenced farmer.
        """
        idempotency_key = extract_idempotency_key(request)
        if not idempotency_key:
            return Response(
                {"error": "Idempotency-Key header is required for payment initiation"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PaymentInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        farmer_model = self._farmer_model()
        try:
            farmer = farmer_model.objects.get(pk=data["farmer_id"])
        except farmer_model.DoesNotExist:
            return api_utils.detail_response("Farmer not found.", status.HTTP_404_NOT_FOUND)

        listing, listing_error = self._resolve_listing(data.get("listing_id"), farmer)
        if listing_error is not None:
            return listing_error

        record, created = IdempotencyService.check_or_create(
            idempotency_key,
            data["farmer_id"],
            data["amount"],
            data["provider"],
            is_emergency=data.get("is_emergency", False),
        )
        if not created:
            payload = PaymentRecordSerializer(record).data
            lipila_payload = PaymentService.lipila_checkout_payload(
                record,
                extra={
                    "payer_email": (data.get("payer_email") or "").strip(),
                    "phone_number": data.get("phone_number"),
                },
            )
            if lipila_payload:
                payload["lipila"] = lipila_payload
                payload["lenco"] = lipila_payload
            response = api_utils.data_response(payload, status.HTTP_200_OK)
            response["Idempotency-Replayed"] = "true"
            return response

        if listing is not None:
            record.listing = listing
            record.save(update_fields=["listing"])

        record = PaymentService.initiate(
            farmer=farmer,
            amount=data["amount"],
            provider=data["provider"],
            initiated_by=request.user,
            idempotency_key=idempotency_key,
            payment_record=record,
            payment_method=data.get("payment_method", "mobile_money"),
            phone_number=data.get("phone_number"),
            bank_account=data.get("bank_account"),
            description=data.get("description", ""),
            payer_email=data.get("payer_email"),
            is_emergency=data.get("is_emergency", False),
            is_tax_exempt=data.get("is_tax_exempt", False),
            tax_exemption_reference=data.get("tax_exemption_reference", ""),
        )
        payload = PaymentRecordSerializer(record).data
        lipila_payload = PaymentService.lipila_checkout_payload(
            record,
            extra={
                "payer_email": (data.get("payer_email") or "").strip(),
                "phone_number": data.get("phone_number"),
            },
        )
        if lipila_payload:
            payload["lipila"] = lipila_payload
            payload["lenco"] = lipila_payload
        return api_utils.data_response(payload, status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def disburse(self, request):
        """POST /api/v1/payments/disburse/: initiate a disbursement to a farmer.

        Sends funds from the platform Lipila wallet to the farmer's mobile money
        or bank account using Lipila's disbursement endpoints.
        """
        idempotency_key = extract_idempotency_key(request)
        if not idempotency_key:
            return Response(
                {"error": "Idempotency-Key header is required for disbursement initiation"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PaymentInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        farmer_model = self._farmer_model()
        try:
            farmer = farmer_model.objects.get(pk=data["farmer_id"])
        except farmer_model.DoesNotExist:
            return api_utils.detail_response("Farmer not found.", status.HTTP_404_NOT_FOUND)

        listing, listing_error = self._resolve_listing(data.get("listing_id"), farmer)
        if listing_error is not None:
            return listing_error

        disbursement_method = str(data.get("payment_method", "mobile_money") or "mobile_money").strip().lower()
        record, created = IdempotencyService.check_or_create(
            idempotency_key,
            data["farmer_id"],
            data["amount"],
            PaymentRecord.Provider.LIPILA,
            is_emergency=data.get("is_emergency", False),
        )
        if not created:
            payload = PaymentRecordSerializer(record).data
            response = api_utils.data_response(payload, status.HTTP_200_OK)
            response["Idempotency-Replayed"] = "true"
            return response

        if listing is not None:
            record.listing = listing
            record.save(update_fields=["listing"])

        try:
            record = PaymentService.initiate_disbursement(
                farmer=farmer,
                amount=data["amount"],
                initiated_by=request.user,
                idempotency_key=idempotency_key,
                payment_record=record,
                disbursement_method=disbursement_method,
                nominee_id=data.get("nominee_id"),
                phone_number=data.get("phone_number"),
                bank_account=data.get("bank_account"),
                swift_code=data.get("bank_account") and "ZNCOZMLU",
                description=data.get("description", ""),
                payer_email=data.get("payer_email"),
            )
        except ValueError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        payload = PaymentRecordSerializer(record).data
        return api_utils.data_response(payload, status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def authorize(self, request, pk=None):
        record = self.get_object()
        if record.status not in {PaymentRecord.Status.PENDING, PaymentRecord.Status.PROCESSING}:
            return api_utils.detail_response("Only pending payments can be authorised.", status.HTTP_400_BAD_REQUEST)

        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata.update(
            {
                "authorised_by_id": str(request.user.id),
                "authorised_by_name": getattr(request.user, "full_name", "Moderator"),
                "authorised_at": timezone.now().isoformat(),
            }
        )
        record.metadata = metadata
        record.status = PaymentRecord.Status.COMPLETED
        record.failure_reason = ""
        record.save(update_fields=["metadata", "status", "failure_reason", "updated_at"])
        import_module("apps.blockchain.services").ChainLedgerService().create_block_for_payment(record)
        return api_utils.data_response(PaymentRecordSerializer(record).data, status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        record = self.get_object()
        if record.status not in {PaymentRecord.Status.PENDING, PaymentRecord.Status.PROCESSING}:
            return api_utils.detail_response("Only pending payments can be rejected.", status.HTTP_400_BAD_REQUEST)

        reason = str(request.data.get("reason") or "Rejected by moderator").strip()
        metadata = record.metadata if isinstance(record.metadata, dict) else {}
        metadata.update(
            {
                "authorised_by_id": str(request.user.id),
                "authorised_by_name": getattr(request.user, "full_name", "Moderator"),
                "rejected_at": timezone.now().isoformat(),
            }
        )
        record.metadata = metadata
        record.status = PaymentRecord.Status.FAILED
        record.failure_reason = reason
        record.save(update_fields=["metadata", "status", "failure_reason", "updated_at"])
        return api_utils.data_response(PaymentRecordSerializer(record).data, status.HTTP_200_OK)


class PaymentWebhookView(WebhookSignatureVerificationMixin, APIView):
    """Receive callbacks from payment providers."""

    permission_classes = [AllowAny]

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT})
    def post(self, request):
        provider = request.META.get(self.provider_header, "") or "LIPILA"
        signature = request.META.get("HTTP_WEBHOOK_SIGNATURE", "") or request.META.get("HTTP_X_WEBHOOK_SIGNATURE", "")
        _, status_code = PaymentService.process_webhook(
            provider=provider,
            payload=request.data,
            raw_body=request.body,
            signature=signature,
            headers=request.META,
        )
        if status_code == status.HTTP_400_BAD_REQUEST:
            return api_utils.detail_response("Missing reference or invalid signature.", status_code)
        if status_code == status.HTTP_404_NOT_FOUND:
            return api_utils.detail_response("Unknown reference.", status_code)

        return api_utils.detail_response("Callback processed.")
