"""Analytics models — FarmerScore persistence and controlled sharing."""
from datetime import timedelta
from decimal import Decimal
import secrets
import uuid

from django.db import models
from django.utils import timezone


class FarmerCreditScore(models.Model):
    """Persisted FarmerScore snapshot for a single farmer and season."""

    class Band(models.TextChoices):
        UNRATED = "UNRATED", "Unrated"
        SILVER = "SILVER", "Silver"
        GOLD = "GOLD", "Gold"
        PLATINUM = "PLATINUM", "Platinum"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.CASCADE, related_name="credit_scores")
    season = models.CharField(max_length=20, help_text="e.g. 2025/26")

    score = models.DecimalField(max_digits=5, decimal_places=1, help_text="0–100 scale")
    band = models.CharField(
        max_length=20,
        choices=Band.choices,
        default=Band.UNRATED,
    )
    signals = models.JSONField(
        default=dict,
        blank=True,
        help_text="Raw signal dict — each key is a signal name, value is 0.0–1.0.",
    )
    computed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "analytics_credit_score"
        ordering = ["-computed_at"]
        unique_together = [("farmer", "season")]
        indexes = [
            models.Index(fields=["season", "band"], name="idx_credit_score_season_band"),
            models.Index(fields=["farmer", "computed_at"], name="idx_cr_score_farmer_comp"),
        ]

    def __str__(self) -> str:
        return f"FarmerScore {self.farmer} — {self.score}/100 ({self.season})"


class FarmerConsentKey(models.Model):
    """Time-bound public access token for sharing FarmerScore with partners."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.CASCADE, related_name="score_consent_keys")
    season = models.CharField(max_length=20)
    consent_key = models.CharField(max_length=48, unique=True, db_index=True)
    purpose = models.CharField(max_length=120, blank=True)
    issued_by = models.ForeignKey(
        "authentication.CustomUser",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="issued_farmer_score_consent_keys",
    )
    expires_at = models.DateTimeField()
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "analytics_farmer_consent_key"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["consent_key", "is_active"], name="idx_consent_key_active"),
            models.Index(fields=["farmer", "season"], name="idx_consent_farmer_season"),
        ]

    def __str__(self) -> str:
        return f"ConsentKey {self.farmer} ({self.season})"

    def save(self, *args, **kwargs):
        if not self.consent_key:
            self.consent_key = secrets.token_urlsafe(24)
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(days=30)
        super().save(*args, **kwargs)

    @property
    def is_valid(self) -> bool:
        return self.is_active and self.expires_at > timezone.now()


class YieldPrediction(models.Model):
    """Persisted HarvestIQ prediction snapshot for a farmer and season."""

    class ConfidenceBand(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.CASCADE, related_name="yield_predictions")
    season = models.CharField(max_length=20, help_text="e.g. 2025/26")
    predicted_kg_per_hectare = models.DecimalField(max_digits=12, decimal_places=2)
    predicted_total_kg = models.DecimalField(max_digits=14, decimal_places=2)
    farm_size_ha = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    crop_type = models.CharField(max_length=30)
    confidence_band = models.CharField(max_length=10, choices=ConfidenceBand.choices, default=ConfidenceBand.LOW)
    risk_flags = models.JSONField(default=list, blank=True)
    input_snapshot = models.JSONField(default=dict, blank=True)
    computed_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "analytics_yield_prediction"
        ordering = ["-computed_at"]
        unique_together = [("farmer", "season")]
        indexes = [
            models.Index(fields=["season", "confidence_band"], name="idx_yield_pred_season_conf"),
            models.Index(fields=["farmer", "computed_at"], name="idx_yield_pred_farmer_comp"),
        ]

    def __str__(self) -> str:
        return f"YieldPrediction {self.farmer} ({self.season})"
