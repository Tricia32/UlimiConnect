"""CropGuard domain models."""
import uuid

from django.conf import settings
from django.contrib.gis.db import models


class CropGuardDetection(models.Model):
    class SeverityChoices(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class SubmittedByRole(models.TextChoices):
        FIELD_OFFICER = "field_officer", "Field Officer"
        FARMER = "farmer", "Farmer"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey(
        "farmers.Farmer", on_delete=models.PROTECT, related_name="detections"
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_detections",
    )
    submitted_by_role = models.CharField(
        max_length=40,
        choices=SubmittedByRole.choices,
        help_text="Snapshot of submitter role at submission time",
    )
    camp = models.CharField(max_length=100)
    image_url = models.URLField()
    image_r2_key = models.CharField(max_length=200)
    thumbnail_url = models.URLField(null=True, blank=True)
    thumbnail_r2_key = models.CharField(max_length=200, null=True, blank=True)
    disease_label = models.CharField(max_length=150)
    confidence = models.DecimalField(max_digits=5, decimal_places=4)
    severity = models.CharField(max_length=10, choices=SeverityChoices.choices)
    gps_location = models.PointField(srid=4326, null=True, blank=True)
    advisory_text = models.TextField(null=True, blank=True)
    advisory_sent = models.BooleanField(default=False)
    advisory_sent_at = models.DateTimeField(null=True, blank=True)
    is_verified = models.BooleanField(default=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_detections",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    alert_staff = models.BooleanField(default=False)
    alert_staff_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cropguard_detection"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["farmer"], name="idx_cropguard_farmer"),
            models.Index(fields=["camp"], name="idx_cropguard_camp"),
            models.Index(fields=["disease_label"], name="idx_cropguard_disease"),
            models.Index(fields=["severity"], name="idx_cropguard_severity"),
            models.Index(fields=["created_at"], name="idx_cropguard_created"),
        ]

    def __str__(self):
        return f"{self.disease_label} ({self.severity}) - {self.camp}"


class CropGuardAdvisory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    disease_label = models.CharField(max_length=150)
    severity = models.CharField(max_length=10, choices=CropGuardDetection.SeverityChoices.choices)
    advisory_text_en = models.TextField()
    advisory_text_bem = models.TextField(blank=True)
    advisory_text_nya = models.TextField(blank=True)
    advisory_text_toi = models.TextField(blank=True)
    treatment_steps = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cropguard_advisory"
        constraints = [
            models.UniqueConstraint(fields=["disease_label", "severity"], name="unique_cropguard_advisory_disease_severity")
        ]

    def __str__(self):
        return f"{self.disease_label} ({self.severity})"
