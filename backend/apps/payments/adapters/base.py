"""
Abstract base class for payment adapters.

Each mobile money / bank integration implements this interface.
"""
from abc import ABC, abstractmethod


class PaymentAdapter(ABC):
    """Contract that every payment provider adapter must satisfy."""

    @abstractmethod
    def send(self, payment_record, **kwargs) -> dict:
        """
        Initiate a payment with the provider.

        Args:
            payment_record: ``PaymentRecord`` instance with amount, farmer, etc.
            **kwargs: Extra data such as phone_number or bank_account.

        Returns:
            dict with at least ``{"reference": "<provider-transaction-id>"}``.

        Raises:
            PaymentAdapterError on any failure.
        """
        ...

    @abstractmethod
    def check_status(self, reference: str) -> dict:
        """
        Query the provider for the status of a transaction.

        Returns:
            dict with ``{"status": "...", "metadata": {...}}``.
        """
        ...

    @abstractmethod
    def reverse(self, reference: str, reason: str = "") -> dict:
        """
        Request a reversal / refund for a completed transaction.

        Returns:
            dict with reversal result.
        """
        ...


class PaymentAdapterError(Exception):
    """Raised when a payment adapter call fails."""

    def __init__(self, message: str, provider: str = "", reference: str = ""):
        self.provider = provider
        self.reference = reference
        super().__init__(message)
