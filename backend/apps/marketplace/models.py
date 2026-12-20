"""Marketplace models: buyers, produce listings, buyer inquiries, ratings and reports."""
from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

LISTING_LIFETIME_DAYS = 30
REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I: read aloud over the phone


def default_listing_expiry():
    return timezone.now() + timedelta(days=LISTING_LIFETIME_DAYS)


def generate_reference_code() -> str:
    return "UL-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))


class BuyerProfile(models.Model):
    """An individual or organisation buying produce, including traders and cooperatives."""

    class BuyerType(models.TextChoices):
        HOUSEHOLD = "HOUSEHOLD", "Household"
        SCHOOL = "SCHOOL", "School"
        SMALL_BUSINESS = "SMALL_BUSINESS", "Small business"
        RESTAURANT = "RESTAURANT", "Restaurant"
        TRADER = "TRADER", "Trader"
        COOPERATIVE = "COOPERATIVE", "Cooperative"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="buyer_profile",
    )
    buyer_type = models.CharField(
        max_length=20, choices=BuyerType.choices, default=BuyerType.HOUSEHOLD
    )
    organisation_name = models.CharField(max_length=200, blank=True)
    province = models.CharField(max_length=50, blank=True)
    district_text = models.CharField(max_length=80, blank=True)
    district = models.ForeignKey(
        "farmers.District",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="buyers",
    )
    area = models.CharField(
        max_length=120, blank=True, help_text="Township, market or neighbourhood."
    )
    terms_accepted_at = models.DateTimeField(
        help_text="When the buyer accepted that deals are made between buyer and farmer.",
    )
    contact_consent_at = models.DateTimeField(
        help_text="When the buyer agreed to share their phone number with farmers they contact.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketplace_buyer"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def display_name(self) -> str:
        return self.organisation_name or getattr(self.user, "full_name", "") or "Buyer"


class ProduceListing(models.Model):
    """A lot for sale with an asking price, availability date and optional meeting point."""

    class Unit(models.TextChoices):
        MEDA = "MEDA", "meda (5 L)"
        KG = "KG", "kg"
        BAG_25KG = "BAG_25KG", "25 kg bag"
        BAG_50KG = "BAG_50KG", "50 kg bag"
        TONNE = "TONNE", "tonne"
        CRATE = "CRATE", "crate"
        BUNCH = "BUNCH", "bunch"
        EACH = "EACH", "each"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        RESERVED = "RESERVED", "Collection agreed"
        SOLD = "SOLD", "Sold"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        EXPIRED = "EXPIRED", "Expired"
        REMOVED = "REMOVED", "Removed by moderator"

    class Source(models.TextChoices):
        APP = "APP", "Mobile app"
        USSD = "USSD", "USSD"
        OFFICER = "OFFICER", "Extension officer"

    KG_PER_UNIT = {
        Unit.KG: Decimal("1"),
        Unit.BAG_25KG: Decimal("25"),
        Unit.BAG_50KG: Decimal("50"),
        Unit.TONNE: Decimal("1000"),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference_code = models.CharField(
        max_length=12,
        unique=True,
        editable=False,
        help_text="Short code a farmer or buyer can quote by phone or SMS.",
    )
    farmer = models.ForeignKey(
        "farmers.Farmer", on_delete=models.CASCADE, related_name="listings"
    )
    crop_type = models.ForeignKey(
        "farmers.CropType",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="listings",
    )
    produce_name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    quantity = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    unit = models.CharField(max_length=12, choices=Unit.choices, default=Unit.KG)
    price_zmw = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Asking price per unit in Zambian kwacha.",
    )

    # Location is copied from the farmer profile when the listing is created.
    province = models.CharField(max_length=50, blank=True)
    district_text = models.CharField(max_length=80, blank=True)
    district = models.ForeignKey(
        "farmers.District",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="listings",
    )
    location_note = models.CharField(
        max_length=160, blank=True, help_text="Village, market or landmark for collection."
    )

    # Explicitly selected public meeting point. Never copied from farm GPS.
    meeting_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    meeting_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    available_from = models.DateField(default=timezone.localdate)
    expires_at = models.DateTimeField(default=default_listing_expiry)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.APP)
    contact_consent_at = models.DateTimeField(
        help_text="When the farmer agreed that their phone number is shared with buyers who enquire.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_listings",
    )

    sold_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="removed_listings",
    )
    removal_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketplace_listing"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "expires_at"], name="idx_listing_status_expiry"),
            models.Index(fields=["province", "district_text"], name="idx_listing_location"),
            models.Index(fields=["produce_name"], name="idx_listing_produce"),
        ]

    def __str__(self) -> str:
        return f"{self.reference_code} {self.produce_name} ({self.status})"

    def save(self, *args, **kwargs):
        if not self.reference_code:
            code = generate_reference_code()
            while ProduceListing.objects.filter(reference_code=code).exists():
                code = generate_reference_code()
            self.reference_code = code
        super().save(*args, **kwargs)

    @property
    def is_open(self) -> bool:
        return self.status == self.Status.ACTIVE and self.expires_at > timezone.now()

    @property
    def quantity_kg(self) -> Decimal | None:
        """Quantity in kilograms, or None for units that are not a weight."""
        factor = self.KG_PER_UNIT.get(self.unit)
        return None if factor is None else Decimal(self.quantity) * factor

    @property
    def total_value_zmw(self) -> Decimal:
        return (Decimal(self.quantity) * Decimal(self.price_zmw)).quantize(Decimal("0.01"))

    @classmethod
    def open_listings(cls):
        return cls.objects.filter(status=cls.Status.ACTIVE, expires_at__gt=timezone.now())


class ListingInquiry(models.Model):
    """A buyer contacting a farmer about a listing. Opening one shares phone numbers both ways."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        RESPONDED = "RESPONDED", "Farmer responded"
        COMPLETED = "COMPLETED", "Deal completed"
        DECLINED = "DECLINED", "Declined by farmer"
        CANCELLED = "CANCELLED", "Cancelled by buyer"

    ACTIVE_STATUSES = (Status.OPEN, Status.RESPONDED)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    listing = models.ForeignKey(
        ProduceListing, on_delete=models.CASCADE, related_name="inquiries"
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listing_inquiries"
    )
    message = models.CharField(max_length=300, blank=True)
    quantity_wanted = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    # Structured offers cover a whole lot. Legacy contact-only enquiries stay valid.
    offer_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    pickup_date = models.DateField(null=True, blank=True)
    destination = models.CharField(max_length=150, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    farmer_notified_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketplace_inquiry"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "buyer"],
                condition=Q(status__in=["OPEN", "RESPONDED"]),
                name="unique_active_inquiry_per_buyer",
            )
        ]

    def __str__(self) -> str:
        return f"Inquiry on {self.listing.reference_code} by {self.buyer_id} ({self.status})"


class HaulQuote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey(ListingInquiry, related_name="quotes", on_delete=models.CASCADE)
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fee = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fee", "created_at"]
        constraints = [models.UniqueConstraint(fields=["inquiry", "driver"], name="one_driver_quote")]


class Rating(models.Model):
    """A rating one party gives the other after a completed deal."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey(
        ListingInquiry, on_delete=models.CASCADE, related_name="ratings"
    )
    rater = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_given"
    )
    ratee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_received"
    )
    score = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.CharField(max_length=300, blank=True)
    is_hidden = models.BooleanField(
        default=False, help_text="Hidden by a moderator; excluded from averages."
    )
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="hidden_ratings",
    )
    hidden_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "marketplace_rating"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["inquiry", "rater"], name="unique_rating_per_inquiry_rater"
            )
        ]

    def __str__(self) -> str:
        return f"{self.score}/5 for {self.ratee_id}"


class ListingReport(models.Model):
    """A user flagging a listing for a moderator to review."""

    class Reason(models.TextChoices):
        FAKE = "FAKE", "Fake or misleading"
        UNAVAILABLE = "UNAVAILABLE", "Produce not available"
        WRONG_PRICE = "WRONG_PRICE", "Wrong price or quantity"
        OFFENSIVE = "OFFENSIVE", "Offensive content"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        UPHELD = "UPHELD", "Upheld"
        DISMISSED = "DISMISSED", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    listing = models.ForeignKey(
        ProduceListing, on_delete=models.CASCADE, related_name="reports"
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listing_reports"
    )
    reason = models.CharField(max_length=12, choices=Reason.choices)
    details = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resolved_listing_reports",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "marketplace_listing_report"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "reporter"], name="unique_report_per_listing_reporter"
            )
        ]

    def __str__(self) -> str:
        return f"Report on {self.listing.reference_code}: {self.reason} ({self.status})"
