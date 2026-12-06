"""AgroBot webhook API views."""
import hashlib
import hmac
import logging
from importlib import import_module

from django.conf import settings
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .services import WebhookService, WhatsAppCloudAPIService

logger = logging.getLogger(__name__)
api_utils = import_module("utils.api")


class WhatsAppWebhookView(APIView):
    """Receive callbacks from WhatsApp Business API."""
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "agrobot_whatsapp"

    @staticmethod
    def _expected_signature(body: bytes) -> str:
        secret = getattr(settings, "WHATSAPP_WEBHOOK_SECRET", "") or getattr(settings, "WHATSAPP_API_TOKEN", "")
        if not secret:
            return ""
        return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def _signature_is_valid(self, request) -> bool:
        expected = self._expected_signature(request.body)
        signature = request.META.get("HTTP_X_HUB_SIGNATURE_256", "")
        if not expected:
            return False
        return hmac.compare_digest(expected, signature)

    @extend_schema(
        parameters=[
            OpenApiParameter("hub.mode", OpenApiTypes.STR, OpenApiParameter.QUERY),
            OpenApiParameter("hub.verify_token", OpenApiTypes.STR, OpenApiParameter.QUERY),
            OpenApiParameter("hub.challenge", OpenApiTypes.INT, OpenApiParameter.QUERY),
        ],
        responses={200: OpenApiTypes.INT, 403: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        """Webhook verification challenge."""
        mode = request.query_params.get("hub.mode")
        token = request.query_params.get("hub.verify_token")
        challenge = request.query_params.get("hub.challenge")

        if mode == "subscribe" and token == settings.WHATSAPP_VERIFY_TOKEN:
            return Response(int(challenge), status=status.HTTP_200_OK)
        return Response(status=status.HTTP_403_FORBIDDEN)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT, 500: OpenApiTypes.OBJECT})
    def post(self, request):
        """Handle incoming messages."""
        if not self._signature_is_valid(request):
            return api_utils.detail_response("Invalid WhatsApp signature.", status.HTTP_403_FORBIDDEN)
        try:
            entry = request.data.get("entry", [{}])[0]
            changes = entry.get("changes", [{}])[0]
            value = changes.get("value", {})
            messages = value.get("messages", [])

            for msg in messages:
                reply = WebhookService.handle_whatsapp(msg)
                logger.info("WhatsApp reply: %s", reply[:50])
                WhatsAppCloudAPIService.send_text_message(to_phone=msg.get("from", ""), body=reply)

            return api_utils.data_response({"status": "ok"}, status.HTTP_200_OK)
        except Exception as exc:
            logger.error("WhatsApp webhook error: %s", exc)
            return api_utils.data_response({"status": "error"}, status.HTTP_500_INTERNAL_SERVER_ERROR)


@method_decorator(csrf_exempt, name="dispatch")
class USSDCallbackView(APIView):
    """Handle USSD session callbacks."""
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "agrobot_ussd"

    def _secret_is_valid(self, request) -> bool:
        configured = getattr(settings, "USSD_CALLBACK_SECRET", "")
        if not configured:
            return True
        return hmac.compare_digest(request.META.get("HTTP_X_USSD_SECRET", ""), configured)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.STR, 403: OpenApiTypes.OBJECT})
    def post(self, request):
        if not self._secret_is_valid(request):
            return api_utils.detail_response("Invalid USSD secret.", status.HTTP_403_FORBIDDEN)

        params = request.POST if request.POST else request.data
        session_id = str(params.get("sessionId", "") or "").strip()
        phone = str(params.get("phoneNumber", "") or "").strip()
        text = str(params.get("text", "") or "").strip()

        logger.info(
            "USSD callback session=%s phone=%s text=%s",
            session_id,
            phone,
            text,
        )

        response_text = WebhookService.handle_ussd(session_id, phone, text)
        return HttpResponse(response_text, content_type="text/plain")
