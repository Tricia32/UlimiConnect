"""Blockchain API views."""
from importlib import import_module

from django.core.exceptions import ValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.payments.models import PaymentRecord

from .models import BlockchainBlock
from .serializers import BlockchainAddBlockSerializer, BlockchainBlockSerializer
from .services import ChainLedgerService
from apps.farmers.district_services import DistrictDashboardService

api_utils = import_module("utils.api")
permissions_module = import_module("apps.authentication.permissions")


class BlockchainViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = BlockchainBlock.objects.order_by("index")
    serializer_class = BlockchainBlockSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if getattr(user, "role", None) == "moderator":
            queryset = DistrictDashboardService.blockchain_queryset(user)

        payment_id = self.request.query_params.get("payment_id")
        if payment_id:
            queryset = queryset.filter(payment_id=payment_id)
        return queryset

    def get_permissions(self):
        if self.action == "add_block":
            return [IsAuthenticated(), permissions_module.IsPlatformStaff()]
        if self.action == "verify_reference":
            return [AllowAny()]
        return [IsAuthenticated()]

    @action(detail=False, methods=["get"])
    def verify(self, request):
        result = ChainLedgerService().verify_chain_integrity()
        return api_utils.data_response(result)

    @action(detail=False, methods=["get"], url_path="verify-reference")
    def verify_reference(self, request):
        reference = str(request.query_params.get("reference") or "").strip()
        if not reference:
            return api_utils.detail_response("reference query parameter is required.", status.HTTP_400_BAD_REQUEST)

        payment = (
            PaymentRecord.objects.filter(provider_reference__iexact=reference).first()
            or PaymentRecord.objects.filter(idempotency_key__iexact=reference).first()
        )
        block = None

        if payment is None:
            block = (
                BlockchainBlock.objects.filter(block_hash__iexact=reference).first()
                or BlockchainBlock.objects.filter(polygon_tx_hash__iexact=reference).first()
            )
            if block is None:
                try:
                    block = BlockchainBlock.objects.filter(payment_id=reference).first()
                except (TypeError, ValueError, ValidationError):
                    block = None
            if block is not None:
                payment = PaymentRecord.objects.filter(id=block.payment_id).first()

        if payment is None:
            return api_utils.detail_response("No ChainLedger payment found for that reference.", status.HTTP_404_NOT_FOUND)

        result = ChainLedgerService().verify_payment(payment.id)
        block = block or BlockchainBlock.objects.filter(payment_id=payment.id).order_by("index").first()
        payload = {
            **result,
            "is_valid": result.get("verified"),
            "payment_reference": payment.provider_reference or payment.idempotency_key,
            "listing_reference": getattr(payment.listing, "reference_code", None),
            "provider_reference": payment.provider_reference,
            "block_hash": getattr(block, "block_hash", "") or "",
            "polygon_tx_hash": result.get("polygon_tx_hash") or getattr(block, "polygon_tx_hash", "") or "",
        }
        return api_utils.data_response(payload)

    @action(detail=False, methods=["post"])
    def add_block(self, request):
        serializer = BlockchainAddBlockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            payment_record = PaymentRecord.objects.get(pk=serializer.validated_data["payment_id"])
        except PaymentRecord.DoesNotExist:
            return api_utils.detail_response("Payment record not found.", status.HTTP_404_NOT_FOUND)

        try:
            block = ChainLedgerService().create_block(payment_record)
        except ValueError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        return api_utils.data_response(BlockchainBlockSerializer(block).data, status.HTTP_201_CREATED)
