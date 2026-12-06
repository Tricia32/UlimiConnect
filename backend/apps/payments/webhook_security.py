"""Webhook signature validation for payment providers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

from django.conf import settings
from rest_framework.exceptions import PermissionDenied


def compute_signature(payload: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def verify_lenco_signature(payload: bytes, signature: str, secret: str | None = None) -> bool:
    used_secret = secret or getattr(settings, "LENCO_WEBHOOK_SECRET", "")
    if not used_secret or not signature:
        return False
    return hmac.compare_digest(compute_signature(payload, used_secret), signature)


def _decode_lipila_secret(secret: str) -> bytes:
    candidate = secret.removeprefix("whsec_")
    try:
        return base64.b64decode(candidate)
    except Exception:
        return candidate.encode()


def _lipila_expected_signature(payload: bytes, webhook_id: str, webhook_timestamp: str, secret: str) -> str:
    signed_payload = b".".join([webhook_id.encode(), webhook_timestamp.encode(), payload])
    digest = hmac.new(_decode_lipila_secret(secret), signed_payload, hashlib.sha256).digest()
    return "v1," + base64.b64encode(digest).decode()


def verify_lipila_signature(
    payload: bytes,
    signature: str,
    webhook_id: str,
    webhook_timestamp: str,
    secret: str | None = None,
) -> bool:
    used_secret = secret or getattr(settings, "LIPILA_WEBHOOK_SECRET", "") or getattr(settings, "LENCO_WEBHOOK_SECRET", "")
    if not used_secret or not signature or not webhook_id or not webhook_timestamp:
        return False

    try:
        if abs(time.time() - int(webhook_timestamp)) > 300:
            return False
    except (TypeError, ValueError):
        return False

    expected = _lipila_expected_signature(payload, webhook_id, webhook_timestamp, used_secret)
    received_signatures = [item.strip() for item in signature.split(" ") if item.strip()]
    return any(hmac.compare_digest(expected, item) for item in received_signatures)


def verify_provider_signature(provider: str, payload: bytes, signature: str, headers: dict | None = None) -> bool:
    provider_name = (provider or "").upper()
    headers = headers or {}
    webhook_id = headers.get("HTTP_WEBHOOK_ID") or headers.get("HTTP_X_WEBHOOK_ID") or ""
    webhook_timestamp = headers.get("HTTP_WEBHOOK_TIMESTAMP") or headers.get("HTTP_X_WEBHOOK_TIMESTAMP") or ""

    if provider_name in {"LIPILA", "LENCO"}:
        if webhook_id and webhook_timestamp and signature.startswith("v1,"):
            return verify_lipila_signature(payload, signature, webhook_id, webhook_timestamp)
        return verify_lenco_signature(payload, signature)
    return False


class WebhookSignatureVerificationMixin:
    provider_header = "HTTP_X_PROVIDER"

    def verify_signature(self, request) -> None:
        provider = request.META.get(self.provider_header, "") or "LIPILA"
        signature = request.META.get("HTTP_WEBHOOK_SIGNATURE", "") or request.META.get("HTTP_X_WEBHOOK_SIGNATURE", "")
        if not verify_provider_signature(provider, request.body, signature, request.META):
            raise PermissionDenied("Invalid webhook signature.")

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.verify_signature(request)
