"""Bank adapter using httpx."""
import uuid

import httpx
from django.conf import settings

from .base import PaymentAdapter, PaymentAdapterError


class BankTransferAdapter(PaymentAdapter):
    def __init__(self):
        self.base_url = getattr(settings, "BANK_TRANSFER_API_URL", "").rstrip("/")
        self.api_key = getattr(settings, "BANK_TRANSFER_API_KEY", "")
        self.payments_path = getattr(settings, "BANK_TRANSFER_PAYMENTS_PATH", "/payments")
        self.status_path_template = getattr(settings, "BANK_TRANSFER_STATUS_PATH_TEMPLATE", "/payments/{reference}")
        self.reversal_path_template = getattr(settings, "BANK_TRANSFER_REVERSAL_PATH_TEMPLATE", "/payments/{reference}/reverse")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _ensure_configured(self) -> None:
        if not self.base_url:
            raise PaymentAdapterError("Bank transfer provider is not configured", provider="BANK_TRANSFER")

    def send(self, payment_record, **kwargs) -> dict:
        self._ensure_configured()
        reference = str(uuid.uuid4())
        payload = {
            "reference": reference,
            "amount": str(payment_record.amount),
            "account_number": kwargs.get("bank_account", payment_record.farmer.bank_account_number),
        }
        try:
            response = httpx.post(
                f"{self.base_url}{self.payments_path}",
                json=payload,
                headers=self._headers(),
                timeout=10.0,
            )
            response.raise_for_status()
            return {"reference": response.json().get("reference", reference)}
        except httpx.HTTPError as exc:
            raise PaymentAdapterError(f"Bank send failed: {exc}", provider="BANK_TRANSFER")

    def check_status(self, reference: str) -> dict:
        self._ensure_configured()
        try:
            path = self.status_path_template.format(reference=reference)
            response = httpx.get(f"{self.base_url}{path}", headers=self._headers(), timeout=10.0)
            response.raise_for_status()
            data = response.json()
            return {"status": data.get("status", data.get("data", {}).get("status", "UNKNOWN")), "metadata": data}
        except httpx.HTTPError as exc:
            raise PaymentAdapterError(f"Bank status check failed: {exc}", provider="BANK_TRANSFER", reference=reference)

    def reverse(self, reference: str, reason: str = "") -> dict:
        self._ensure_configured()
        try:
            path = self.reversal_path_template.format(reference=reference)
            response = httpx.post(
                f"{self.base_url}{path}",
                json={"reason": reason},
                headers=self._headers(),
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise PaymentAdapterError(f"Bank reversal failed: {exc}", provider="BANK_TRANSFER", reference=reference)
