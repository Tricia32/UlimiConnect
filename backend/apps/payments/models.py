"""PaymentRecord model: records all payment transactions, partitioned by quarter."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class PaymentRecord(models.Model):
    """Individual payment transaction: immutable audit trail.

    A payment may optionally reference the produce listing it settles.
    """

    class Provider(models.TextChoices):
        LIPILA = "LIPILA", "Lipila"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        AUTHORISED = "AUTHORISED", "Authorised"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        REVERSED = "REVERSED", "Reversed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Client-supplied idempotency token used to prevent duplicate payment initiation.",
    )
    listing = models.ForeignKey(
        "marketplace.ProduceListing",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
        help_text="Produce listing this payment settles (optional).",
    )
    farmer = models.ForeignKey(
        "farmers.Farmer", on_delete=models.PROTECT, related_name="payments"
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="ZMW")
    provider = models.CharField(max_length=20, choices=Provider.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    provider_reference = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    chain_block_index = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    queue_position = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text="FIFO queue position for payment processing.",
    )
    is_emergency = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Emergency payments are prioritised ahead of standard FIFO items.",
    )

    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="initiated_payments",
    )
    failure_reason = models.TextField(blank=True)
    bcl_reference = models.CharField(
        max_length=100, blank=True, db_index=True,
        help_text="BCL (Bank Confirmation Letter) reference from provider.",
    )
    collected_by_nominee = models.BooleanField(
        default=False,
        help_text="True if payment was collected by a registered nominee.",
    )
    nominee_nrc = models.CharField(
        max_length=20, blank=True,
        help_text="NRC of the nominee who collected the payment (if applicable).",
    )
    # Quarter partitioning column
    quarter = models.CharField(
        max_length=7,
        help_text="e.g. 2025-Q1 — used for table partitioning",
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments_record"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["provider", "status"], name="idx_payment_provider_status"),
            models.Index(fields=["quarter"], name="idx_payment_quarter"),
            models.Index(fields=["is_emergency", "queue_position"], name="idx_payment_priority_queue"),
        ]

    def __str__(self):
        return f"{self.provider} | {self.amount} {self.currency} | {self.status}"

    def save(self, *args, **kwargs):
        if not self.quarter:
            current = self.created_at or timezone.now()
            q = (current.month - 1) // 3 + 1
            self.quarter = f"{current.year}-Q{q}"
        super().save(*args, **kwargs)
