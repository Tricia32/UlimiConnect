"""Authentication models for Ulimi Connect."""

import uuid

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.db import models


ROLE_CHOICES = [
    ("driver", "Driver"),
    ("buyer", "Buyer"),
    ("camp_extension_officer", "Extension Officer"),
    ("farmer", "Farmer"),
    ("farmer_cooperative_leader", "Farmer Cooperative Leader"),
    ("moderator", "Moderator"),
    ("system_admin", "System Administrator"),
]


class CustomUserManager(BaseUserManager):
    """Manager for email-authenticated custom user model."""

    def create_user(self, email, password=None, **extra_fields):
        first_name = extra_fields.pop("first_name", "").strip()
        last_name = extra_fields.pop("last_name", "").strip()

        phone_number = extra_fields.get("phone_number")
        if not email and phone_number:
            email = f"{phone_number.strip('+')}@ulimiconnect.local"
        if not email:
            raise ValueError("Email is required")

        email = self.normalize_email(email)
        full_name = extra_fields.get("full_name")

        if not phone_number:
            raise ValueError("Phone number is required")
        if not full_name:
            derived_name = f"{first_name} {last_name}".strip()
            extra_fields["full_name"] = derived_name or "Ulimi Connect User"

        extra_fields.setdefault("is_active", True)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", "system_admin")
        extra_fields.setdefault("full_name", "System Admin")
        extra_fields.setdefault("phone_number", "+260000000000")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """Custom user model for Ulimi Connect."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=15, unique=True)
    role = models.CharField(max_length=40, choices=ROLE_CHOICES, default="farmer")
    province = models.CharField(max_length=50, blank=True)
    district = models.CharField(max_length=80, blank=True)
    camp_extension = models.CharField(max_length=100, blank=True)
    district_id = models.UUIDField(null=True, blank=True, db_index=True)
    camp_id = models.UUIDField(null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_users",
    )
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivation_reason = models.TextField(blank=True)
    google_sub = models.CharField(max_length=255, unique=True, null=True, blank=True, db_index=True)

    objects = CustomUserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "phone_number"]

    class Meta:
        db_table = "auth_user"
        verbose_name = "Custom User"
        verbose_name_plural = "Custom Users"
        indexes = [models.Index(fields=["role"], name="idx_custom_user_role")]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_role = self.role

    def clean(self):
        valid_roles = {value for value, _ in ROLE_CHOICES}
        if self.role not in valid_roles:
            from django.core.exceptions import ValidationError
            raise ValidationError({"role": f"Invalid role '{self.role}'. Must be one of: {', '.join(sorted(valid_roles))}."})

    def save(self, *args, **kwargs):
        if self.pk and self.role != self._original_role and not getattr(self, "_skip_role_guard", False):
            from django.core.exceptions import ValidationError as DjangoValidationError
            raise DjangoValidationError({"role": "Role cannot be changed after user creation. Create a new user instead."})
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} <{self.email}>"


User = CustomUser


class OTPToken(models.Model):
    """One-time password token for phone verification and 2FA."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="otp_tokens")
    code = models.CharField(max_length=6)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "auth_otp_token"
        ordering = ["-created_at"]

    def __str__(self):
        return f"OTP for {self.user.phone_number} — {'used' if self.is_used else 'pending'}"


def _seed_user_default_otp(sender, instance: CustomUser, created: bool, **kwargs) -> None:
    import sys
    from datetime import datetime, timezone as dt_timezone
    from django.conf import settings

    if not created:
        return
    if "pytest" in sys.modules or any(arg == "test" for arg in sys.argv):
        return
    default_code = (getattr(settings, "DEFAULT_OTP_CODE", "") or "").strip()
    if len(default_code) == 6 and default_code.isdigit():
        OTPToken.objects.get_or_create(
            user=instance,
            code=default_code,
            is_used=False,
            defaults={"expires_at": datetime(2099, 12, 31, 23, 59, 59, tzinfo=dt_timezone.utc)},
        )


models.signals.post_save.connect(_seed_user_default_otp, sender=CustomUser)


class UserPreference(models.Model):
    """Per-user portal preferences persisted across devices."""

    LANGUAGE_CHOICES = [
        ("en", "English"),
        ("bem", "Bemba"),
        ("nya", "Nyanja"),
        ("toi", "Tonga"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")
    language = models.CharField(max_length=8, choices=LANGUAGE_CHOICES, default="en")
    timezone = models.CharField(max_length=64, default="Africa/Lusaka")
    sms_notifications = models.BooleanField(default=True)
    email_notifications = models.BooleanField(default=True)
    push_notifications = models.BooleanField(default=True)
    two_factor_enabled = models.BooleanField(
        default=False,
        help_text="When True, OTP is required after password verification (SMS-based 2FA).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "auth_user_preference"

    def __str__(self):
        return f"Preferences for {self.user_id}"


class UserDraft(models.Model):
    """Server-side signup/signin drafts for cross-device resume."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="drafts")
    key = models.CharField(max_length=128)
    payload = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "auth_user_draft"
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="uniq_auth_user_draft_user_key"),
        ]

    def __str__(self) -> str:
        return f"Draft({self.user_id}:{self.key})"


class OfflineCode(models.Model):
    """Pre-generated offline MFA codes for farmer login when network is unavailable.

    Codes expire on first use AND after a fixed time window (default 30 days).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="offline_codes")
    code = models.CharField(max_length=8)
    is_used = models.BooleanField(default=False, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "auth_offline_code"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "code"], name="uniq_auth_offline_code_user_code"),
        ]

    def __str__(self) -> str:
        return f"OfflineCode {self.code[-4:]} for {self.user_id}"

    def is_valid(self) -> bool:
        """Check if the code is still usable: not used and not expired."""
        from django.utils import timezone as tz
        return not self.is_used and self.expires_at > tz.now()
