"""Lipila adapter for mobile-money and card collections, and MoMo/bank disbursements."""
from __future__ import annotations

import uuid

import httpx
from django.conf import settings

from .base import PaymentAdapter, PaymentAdapterError


class LipilaAdapter(PaymentAdapter):
    def __init__(self):
        self.base_url = (
            getattr(settings, "LIPILA_BASE_URL", None)
            or getattr(settings, "LENCO_BASE_URL", None)
            or getattr(settings, "LENCO_API_URL", "https://api.lipila.dev")
        ).rstrip("/")
        self.api_key = (
            getattr(settings, "LIPILA_API_KEY", None)
            or getattr(settings, "LENCO_API_KEY", None)
            or getattr(settings, "LENCO_SECRET_KEY", "")
        )
        self.callback_url = (
            getattr(settings, "LIPILA_CALLBACK_URL", None)
            or getattr(settings, "LENCO_REDIRECT_URL", None)
            or ""
        ).strip()
        self.mode = (getattr(settings, "LIPILA_MODE", None) or getattr(settings, "LENCO_MODE", "collections") or "collections").lower()
        # Collection paths
        self.mobile_money_path = getattr(settings, "LIPILA_MOMO_COLLECTION_PATH", "/api/v1/collections/mobile-money")
        self.card_path = getattr(settings, "LIPILA_CARD_COLLECTION_PATH", "/api/v1/collections/card")
        self.status_path = getattr(settings, "LIPILA_COLLECTION_STATUS_PATH", "/api/v1/collections/check-status")
        # Disbursement paths
        self.momo_disbursement_path = getattr(settings, "LIPILA_MOMO_DISBURSEMENT_PATH", "/api/v1/disbursements/mobile-money")
        self.bank_disbursement_path = getattr(settings, "LIPILA_BANK_DISBURSEMENT_PATH", "/api/v1/disbursements/bank")
        self.disbursement_status_path = getattr(settings, "LIPILA_DISBURSEMENT_STATUS_PATH", "/api/v1/disbursements/check-status")

    def _headers(self) -> dict[str, str]:
        headers = {
            "accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        if self.callback_url:
            headers["callbackUrl"] = self.callback_url
        return headers

    @staticmethod
    def _payment_method(value: str | None) -> str:
        normalized = (value or "mobile_money").strip().lower().replace("-", "_")
        if normalized in {"card", "cards", "bank", "bank_card"}:
            return "card"
        return "mobile_money"

    @staticmethod
    def _reference_id(payment_record, provided: str | None = None) -> str:
        if provided:
            return provided.strip()
        if getattr(payment_record, "provider_reference", ""):
            return str(payment_record.provider_reference)
        return uuid.uuid4().hex[:12]

    @staticmethod
    def _display_country(country: str | None) -> str:
        value = (country or "ZM").strip().upper()
        return value or "ZM"

    def _card_redirect_pair(self, **kwargs) -> tuple[str, str]:
        """Lipila card collections require non-empty backUrl and redirectUrl."""
        explicit_back = (kwargs.get("back_url") or "").strip()
        explicit_redirect = (kwargs.get("redirect_url") or "").strip()
        primary = (
            explicit_redirect
            or explicit_back
            or getattr(settings, "LIPILA_REDIRECT_URL", "")
            or getattr(settings, "LENCO_REDIRECT_URL", "")
            or getattr(settings, "FRONTEND_URL", "")
        ).strip()
        if not primary:
            raise PaymentAdapterError(
                "Card collections need LIPILA_REDIRECT_URL or FRONTEND_URL (3-D Secure return URLs).",
                provider="LIPILA",
            )
        back = explicit_back or primary
        redirect = explicit_redirect or primary
        return back, redirect

    def _mobile_money_payload(self, payment_record, *, reference_id: str, **kwargs) -> dict:
        farmer = payment_record.farmer
        payer_email = (kwargs.get("payer_email") or getattr(getattr(farmer, "user", None), "email", "") or "").strip()
        payload = {
            "referenceId": reference_id,
            "amount": float(payment_record.amount),
            "narration": kwargs.get("description") or payment_record.description or "Ulimi Connect payment",
            "accountNumber": (kwargs.get("phone_number") or farmer.phone_number or "").strip(),
            "currency": payment_record.currency,
        }
        if payer_email:
            payload["email"] = payer_email
        return payload

    def _card_payload(self, payment_record, *, reference_id: str, **kwargs) -> dict:
        farmer = payment_record.farmer
        user = getattr(farmer, "user", None)
        email = (kwargs.get("payer_email") or getattr(user, "email", None) or "").strip()
        if not email:
            raise PaymentAdapterError(
                "Card collections require payer_email or the farmer linked user email.",
                provider="LIPILA",
            )
        phone = (kwargs.get("phone_number") or farmer.phone_number or "").strip()
        default_address = getattr(settings, "LIPILA_DEFAULT_ADDRESS", "Ulimi Connect payer")
        default_zip = getattr(settings, "LIPILA_DEFAULT_ZIP", "10101")
        city = (kwargs.get("city") or getattr(farmer, "district", "") or getattr(farmer, "province", "") or "").strip() or "Lusaka"
        back_url, redirect_url = self._card_redirect_pair(**kwargs)
        customer_info = {
            "firstName": farmer.first_name or "Ulimi Connect",
            "lastName": farmer.last_name or "Farmer",
            "phoneNumber": phone or "+260000000000",
            "city": city,
            "country": self._display_country(kwargs.get("country") or "ZM"),
            "address": (kwargs.get("address") or "").strip() or default_address,
            "zip": (kwargs.get("zip_code") or kwargs.get("zip") or "").strip() or default_zip,
            "email": email,
        }
        collection_request = {
            "referenceId": reference_id,
            "amount": float(payment_record.amount),
            "narration": kwargs.get("description") or payment_record.description or "Ulimi Connect payment",
            "accountNumber": phone or email,
            "currency": payment_record.currency,
            "backUrl": back_url,
            "redirectUrl": redirect_url,
        }
        return {"customerInfo": customer_info, "collectionRequest": collection_request}

    def _momo_disbursement_payload(self, payment_record, *, reference_id: str, **kwargs) -> dict:
        farmer = payment_record.farmer
        payload = {
            "referenceId": reference_id,
            "amount": float(payment_record.amount),
            "accountNumber": (kwargs.get("phone_number") or farmer.phone_number or "").strip(),
            "currency": payment_record.currency,
            "narration": kwargs.get("description") or payment_record.description or "Ulimi Connect disbursement",
        }
        return payload

    def _bank_disbursement_payload(self, payment_record, *, reference_id: str, **kwargs) -> dict:
        farmer = payment_record.farmer
        payload = {
            "referenceId": reference_id,
            "amount": float(payment_record.amount),
            "currency": payment_record.currency,
            "narration": kwargs.get("description") or payment_record.description or "Ulimi Connect disbursement",
            "accountNumber": (kwargs.get("bank_account") or farmer.bank_account_number or "").strip(),
            "swiftCode": (kwargs.get("swift_code") or getattr(farmer, "bank_swift_code", "ZNCOZMLU") or "ZNCOZMLU"),
            "firstName": farmer.first_name or "",
            "lastName": farmer.last_name or "",
            "phoneNumber": (farmer.phone_number or "").strip(),
            "accountHolderName": f"{farmer.first_name} {farmer.last_name}".strip(),
        }
        email = (kwargs.get("payer_email") or getattr(getattr(farmer, "user", None), "email", "") or "").strip()
        if email:
            payload["email"] = email
        return payload

    def send(self, payment_record, **kwargs) -> dict:
        """Initiate a Lipila payment.

        In 'collections' mode (default): posts to mobile-money or card collections.
        In 'disbursements' mode: posts to MoMo or bank disbursement endpoint.
        """
        if settings.DEBUG and not self.api_key:
            import logging
            import uuid
            logger = logging.getLogger(__name__)
            logger.info("Lipila Mock: DEBUG is True and API key is missing. Simulating success.")
            
            ref = self._reference_id(payment_record, kwargs.get("reference_id"))
            return {
                "reference": ref,
                "referenceId": ref,
                "status": "PENDING",
                "providerResponse": {"mock": True, "note": "Simulated success in DEBUG mode"}
            }

        if self.mode == "disbursements":
            disbursement_method = (kwargs.get("disbursement_method") or "mobile_money").strip().lower()
            reference_id = self._reference_id(payment_record, kwargs.get("reference_id"))
            if disbursement_method in {"bank", "bank_transfer"}:
                path = self.bank_disbursement_path
                payload = self._bank_disbursement_payload(payment_record, reference_id=reference_id, **kwargs)
            else:
                path = self.momo_disbursement_path
                payload = self._momo_disbursement_payload(payment_record, reference_id=reference_id, **kwargs)

            try:
                response = httpx.post(
                    f"{self.base_url}{path}",
                    json=payload,
                    headers=self._headers(),
                    timeout=20.0,
                )
                response.raise_for_status()
                data = response.json()
                provider_reference = str(data.get("referenceId") or data.get("reference") or reference_id)
                result = {
                    "reference": provider_reference,
                    "referenceId": provider_reference,
                    "disbursementMethod": disbursement_method,
                    "providerResponse": data,
                }
                if data.get("identifier"):
                    result["identifier"] = data.get("identifier")
                if data.get("paymentType"):
                    result["paymentType"] = data.get("paymentType")
                result["transaction_type"] = "disbursement"
                return result
            except httpx.HTTPError as exc:
                raise PaymentAdapterError(f"Lipila disbursement failed: {exc}", provider="LIPILA")

        # ── Collections mode (default) ────────────────────────────
        payment_method = self._payment_method(kwargs.get("payment_method"))
        reference_id = self._reference_id(payment_record, kwargs.get("reference_id"))

        if payment_method == "card":
            path = self.card_path
            payload = self._card_payload(payment_record, reference_id=reference_id, **kwargs)
        else:
            path = self.mobile_money_path
            payload = self._mobile_money_payload(payment_record, reference_id=reference_id, **kwargs)

        try:
            response = httpx.post(
                f"{self.base_url}{path}",
                json=payload,
                headers=self._headers(),
                timeout=20.0,
            )
            response.raise_for_status()
            data = response.json()
            provider_reference = str(data.get("referenceId") or data.get("reference") or reference_id)
            result = {
                "reference": provider_reference,
                "referenceId": provider_reference,
                "paymentMethod": payment_method,
                "providerResponse": data,
            }
            if data.get("cardRedirectionUrl"):
                result["cardRedirectionUrl"] = data.get("cardRedirectionUrl")
            if data.get("identifier"):
                result["identifier"] = data.get("identifier")
            if data.get("paymentType"):
                result["paymentType"] = data.get("paymentType")
            return result
        except httpx.HTTPError as exc:
            raise PaymentAdapterError(f"Lipila send failed: {exc}", provider="LIPILA")

    def check_status(self, reference: str) -> dict:
        """Check collection status."""
        response = httpx.get(
            f"{self.base_url}{self.status_path}",
            params={"referenceId": reference},
            headers=self._headers(),
            timeout=20.0,
        )
        response.raise_for_status()
        data = response.json()
        raw_status = str(data.get("status") or data.get("data", {}).get("status") or "UNKNOWN").strip()
        normalized = raw_status.upper() if raw_status else "UNKNOWN"
        if normalized in {"SUCCESS", "SUCCESSFUL"}:
            normalized = "SUCCESSFUL"
        elif normalized in {"FAILED", "ERROR"}:
            normalized = "FAILED"
        elif normalized in {"PENDING", "PROCESSING"}:
            normalized = "PROCESSING"
        return {"status": normalized, "metadata": data}

    def check_disbursement_status(self, reference: str) -> dict:
        """Check disbursement status via GET /api/v1/disbursements/check-status."""
        response = httpx.get(
            f"{self.base_url}{self.disbursement_status_path}",
            params={"referenceId": reference},
            headers=self._headers(),
            timeout=20.0,
        )
        response.raise_for_status()
        data = response.json()
        raw_status = str(data.get("status") or data.get("data", {}).get("status") or "UNKNOWN").strip()
        normalized = raw_status.upper() if raw_status else "UNKNOWN"
        if normalized in {"SUCCESS", "SUCCESSFUL"}:
            normalized = "SUCCESSFUL"
        elif normalized in {"FAILED", "ERROR"}:
            normalized = "FAILED"
        elif normalized in {"PENDING", "PROCESSING"}:
            normalized = "PROCESSING"
        return {"status": normalized, "metadata": data}

    def reverse(self, reference: str, reason: str = "") -> dict:
        raise PaymentAdapterError(
            "Lipila collections reversals are not supported via this adapter.",
            provider="LIPILA",
        )