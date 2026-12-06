"""Africa's Talking USSD callback — no auth; AT posts form data directly."""

import logging

from django.http import HttpResponse, QueryDict
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from .services import USSDService

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class USSDCallbackView(View):
    """POST /ussd/callback/ — sessionId, serviceCode, phoneNumber, text."""

    def post(self, request, *args, **kwargs):
        try:
            if request.POST:
                data = request.POST
            else:
                data = QueryDict(mutable=True)
                try:
                    raw = request.body.decode(request.encoding or "utf-8")
                    data = QueryDict(raw, encoding="utf-8")
                except Exception:  # noqa: BLE001
                    logger.debug("Could not parse USSD body as form", exc_info=True)

            session_id = str(data.get("sessionId", "") or data.get("session_id", "")).strip()
            phone = str(data.get("phoneNumber", "") or data.get("phone", "")).strip()
            text = str(data.get("text", "") or "").strip()

            body = USSDService.handle(session_id, phone, text)
        except Exception:
            logger.exception("USSD callback unhandled error")
            body = "END Service unavailable. Please try again later."
        return HttpResponse(body, content_type="text/plain; charset=utf-8")

    def get(self, request, *args, **kwargs):
        return HttpResponse(
            "Method Not Allowed", status=405, content_type="text/plain"
        )
