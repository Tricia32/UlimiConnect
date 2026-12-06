"""Notification models and log."""
import uuid
from django.db import models


class NotificationLog(models.Model):
    """Tracks every notification dispatched by the platform."""

    class Channel(models.TextChoices):
        SMS = "SMS", "SMS"
        PUSH = "PUSH", "Push Notification"
        EMAIL = "EMAIL", "Email"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENT = "SENT", "Sent"
        DELIVERED = "DELIVERED", "Delivered"
        FAILED = "FAILED", "Failed"
        SKIPPED = "SKIPPED", "Skipped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient_phone = models.CharField(max_length=15, blank=True)
    recipient_email = models.EmailField(blank=True)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    provider_response = models.JSONField(default=dict, blank=True)
    retry_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notification_log"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.channel} to {self.recipient_phone or self.recipient_email} — {self.status}"


class NotificationTemplate(models.Model):
    """Editable notification templates used by system admin settings."""

    class Channel(models.TextChoices):
        SMS = "SMS", "SMS"
        PUSH = "PUSH", "Push Notification"
        EMAIL = "EMAIL", "Email"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    template = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notification_template"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} ({self.channel})"
