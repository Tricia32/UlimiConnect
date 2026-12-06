"""Farmers domain models."""

import uuid

from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .managers import ActiveFarmerManager


# ── Location hierarchy ──────────────────────────────────────────────


class Province(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(
        max_length=2, unique=True, help_text="e.g. 'CB' for Copperbelt, 'LS' for Lusaka"
    )

    class Meta:
        db_table = "locations_province"
        ordering = ["name"]

    def __str__(self):
        return self.name


class District(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    province = models.ForeignKey(
        Province, on_delete=models.PROTECT, related_name="districts"
    )
    code = models.CharField(max_length=20, unique=True, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "locations_district"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "province"], name="unique_district_per_province"
            ),
        ]

    def __str__(self):
        return f"{self.name}, {self.province.name}"


class Camp(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    district = models.ForeignKey(
        District, on_delete=models.PROTECT, related_name="camps"
    )
    camp_code = models.CharField(
        max_length=20, unique=True, null=True, blank=True, help_text="Internal camp code"
    )
    approximate_centroid_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    approximate_centroid_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )

    class Meta:
        db_table = "locations_camp"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "district"], name="unique_camp_per_district"
            ),
        ]

    def __str__(self):
        return f"{self.name} — {self.district.name}"


# ── Supporting models ───────────────────────────────────────────────


class CropType(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "farmers_crop_type"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Cooperative(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    registration_number = models.CharField(max_length=50, unique=True)
    district = models.ForeignKey(
        District, on_delete=models.PROTECT, related_name="cooperatives"
    )
    leader = models.ForeignKey(
        "Farmer",
        on_delete=models.SET_NULL,
        related_name="led_cooperatives",
        null=True,
        blank=True,
    )
    leader_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="cooperatives_led",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "farmers_cooperative"
        ordering = ["name"]

    def __str__(self):
        return self.name


# ── Farmer model ────────────────────────────────────────────────────


class Farmer(models.Model):
    """Registered smallholder farmer in the Ulimi Connect platform."""

    class Gender(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    class FarmingType(models.TextChoices):
        SUBSISTENCE = "SUBSISTENCE", "Subsistence"
        COMMERCIAL = "COMMERCIAL", "Commercial"
        EMERGING = "EMERGING", "Emerging"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer_id_display = models.CharField(
        "Farmer ID",
        max_length=20,
        unique=True,
        editable=False,
        null=True,
        blank=True,
        db_index=True,
        help_text="Human-friendly farmer ID (e.g. UC-NDO-2026-00452). Auto-generated on first save.",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="farmer_profile",
        null=True,
        blank=True,
    )
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="registered_farmers",
        null=True,
        blank=True,
    )

    # — Personal info ────────────────────────────────────────────────
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    gender = models.CharField(max_length=1, choices=Gender.choices)
    date_of_birth = models.DateField(null=True, blank=True)
    nrc_number = models.CharField("NRC Number", max_length=20, db_index=True)
    phone_number = models.CharField(max_length=15)
    photo_url = models.URLField(null=True, blank=True)
    photo_r2_key = models.CharField(max_length=200, null=True, blank=True)
    nrc_front_image_url = models.URLField(null=True, blank=True)
    nrc_front_r2_key = models.CharField(max_length=200, null=True, blank=True)
    nrc_back_image_url = models.URLField(null=True, blank=True)
    nrc_back_r2_key = models.CharField(max_length=200, null=True, blank=True)

    # — Location (FK hierarchy) ──────────────────────────────────────
    camp = models.ForeignKey(
        Camp,
        on_delete=models.PROTECT,
        related_name="farmers",
        null=True,
        blank=True,
        help_text="The agricultural camp this farmer belongs to.",
    )
    village = models.CharField(max_length=100, blank=True)
    constituency = models.CharField(max_length=80, blank=True)
    ward = models.CharField(max_length=80, blank=True)

    # — Legacy location text fields (kept during migration, will be removed) ─
    province = models.CharField(max_length=50, blank=True, default="")
    district_text = models.CharField(
        max_length=80, blank=True, default="", db_column="district"
    )
    camp_extension = models.CharField(
        "Agricultural Camp", max_length=100, blank=True, default=""
    )
    district_ref = models.ForeignKey(
        District,
        on_delete=models.PROTECT,
        related_name="farmers_legacy",
        null=True,
        blank=True,
        db_column="district_ref_id",
    )

    # — Farm details ─────────────────────────────────────────────────
    farming_type = models.CharField(
        max_length=20, choices=FarmingType.choices, default=FarmingType.SUBSISTENCE
    )
    total_land_hectares = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    cultivated_hectares = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    primary_crop = models.CharField(
        max_length=50, blank=True, help_text="e.g. maize, sorghum, groundnuts"
    )
    crop_type = models.ForeignKey(
        CropType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="farmers",
    )
    secondary_crops = models.JSONField(
        default=list, blank=True, help_text="List of additional crops"
    )

    # — Cooperative ──────────────────────────────────────────────────
    cooperative_name = models.CharField(max_length=200, blank=True)
    cooperative_registration_number = models.CharField(max_length=50, blank=True)
    cooperative = models.ForeignKey(
        Cooperative,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="members",
    )

    # ── Farm size ───────────────────────────────────────────────
    total_land_ha = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    cultivated_ha = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        help_text="Hectares under active cultivation.",
    )
    # — Banking / mobile money ───────────────────────────────────────
    mobile_money_number = models.CharField(max_length=15, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account_number = models.CharField(max_length=30, blank=True)

    # ── Nominee / alternate payee ────────────────────
    nominee_name = models.CharField(
        max_length=200, blank=True,
        help_text="Full name of nominated alternate payee.",
    )
    nominee_nrc = models.CharField(
        max_length=20, blank=True,
        help_text="NRC number of the nominee.",
    )
    nominee_phone_number = models.CharField(
        max_length=15, blank=True,
        help_text="Phone number of the nominee (for mobile money).",
    )
    nominee_relationship = models.CharField(
        max_length=50, blank=True,
        help_text="Relationship to farmer (e.g. spouse, child, sibling).",
    )
    nominee_bank_name = models.CharField(max_length=100, blank=True)
    nominee_bank_account_number = models.CharField(max_length=30, blank=True)
    nominee_mobile_money_number = models.CharField(max_length=15, blank=True)

    # ── Facial biometrics ─────────────────────────────────────────────
    class BiometricStatus(models.TextChoices):
        NONE = "NONE", "Not Enrolled"
        SELF_ENROLLED = "SELF_ENROLLED", "Self-Enrolled (Pending Handshake)"
        VERIFIED = "VERIFIED", "Verified"
        REVOKED = "REVOKED", "Revoked"

    face_template = models.JSONField(
        default=dict,
        blank=True,
        help_text="Encrypted 512-dim facial embedding (v, algo, dims, payload).",
    )
    biometric_status = models.CharField(
        max_length=20,
        choices=BiometricStatus.choices,
        default=BiometricStatus.NONE,
    )
    biometric_enrolled_at = models.DateTimeField(null=True, blank=True)
    biometric_verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="biometric_verifications_done",
    )
    biometric_last_verified_at = models.DateTimeField(null=True, blank=True)

    # — Status flags ─────────────────────────────────────────────────
    is_verified = models.BooleanField(default=False)
    verification_status = models.CharField(
        max_length=20,
        choices=[
            ("PENDING", "Pending"),
            ("VERIFIED", "Verified"),
            ("REJECTED", "Rejected"),
        ],
        default="PENDING",
    )
    is_deleted = models.BooleanField(default=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_farmers",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="deleted_farmers",
    )
    deleted_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rejected_farmers",
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    # — ZIAMIS integration ───────────────────────────────────────────
    ziamis_phone_verified = models.BooleanField(default=False)
    ziamis_verified_at = models.DateTimeField(null=True, blank=True)
    farmer_details_source = models.CharField(max_length=20, null=True, blank=True)

    # — USSD (Africa's Talking) —──────────────────────────────────────
    pin_hash = models.CharField(max_length=128, default="")
    is_default_pin = models.BooleanField(default=True)
    ussd_locked = models.BooleanField(default=False)
    preferred_language = models.CharField(
        max_length=3,
        default="en",
        help_text="en | bem | nya | ton",
    )

    # — GPS coordinates ──────────────────────────────────────────────
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    gps_location = gis_models.PointField(srid=4326, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Managers
    objects = ActiveFarmerManager()
    all_objects = models.Manager()

    class Meta:
        db_table = "farmers_farmer"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["nrc_number"],
                condition=Q(is_deleted=False),
                name="unique_active_nrc",
            )
        ]
        indexes = [
            models.Index(fields=["camp"], name="idx_farmer_camp"),
            models.Index(fields=["nrc_number"], name="idx_farmer_nrc"),
            models.Index(fields=["cooperative_name"], name="idx_farmer_coop"),
            gis_models.Index(fields=["gps_location"], name="idx_farmer_gps"),
        ]

    def __str__(self):
        return f"{self.first_name} {self.last_name} — {self.nrc_number}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def district_name(self):
        """Return the district name from the camp FK hierarchy."""
        if self.camp_id:
            return self.camp.district.name
        return self.district_text or ""

    @property
    def district(self):
        """Backward-compatible accessor for legacy district text usage."""
        return self.district_name

    @district.setter
    def district(self, value):
        self.district_text = value or ""

    @property
    def province_name(self):
        """Return the province name from the camp FK hierarchy."""
        if self.camp_id:
            return self.camp.district.province.name
        return self.province or ""

    @property
    def camp_name(self):
        """Return the camp name from the camp FK."""
        if self.camp_id:
            return self.camp.name
        return self.camp_extension or ""

    @property
    def farm_size_ha(self):
        """Backward-compat alias."""
        return self.total_land_ha

    def _generate_farmer_id_display(self):
        """
        Generate a unique human-friendly farmer ID in the format:
        UC-[DISTRICT_CODE]-[YEAR]-[5-digit sequential number]

        Example: UC-NDO-2026-00452

        District code is pulled from the camp's district (3-letter uppercase),
        or "NAT" if no camp/district is assigned.
        The 5-digit sequential number is unique per district + year.
        """
        from django.db import transaction
        from django.utils import timezone

        # Get district code
        district_code = "NAT"
        if self.camp_id and hasattr(self.camp, "district") and self.camp.district:
            district = self.camp.district
            # Try to get 3-letter code from district.code field
            if district.code and len(district.code) >= 3:
                district_code = district.code[:3].upper()
            else:
                # Fallback: generate from district name (first 3 letters)
                district_code = district.name[:3].upper().replace(" ", "")
        elif self.district_ref_id:
            # Fallback to legacy district_ref
            district = self.district_ref
            if district.code and len(district.code) >= 3:
                district_code = district.code[:3].upper()
            else:
                district_code = district.name[:3].upper().replace(" ", "")

        # Get current year
        year = timezone.now().year

        # Generate sequential number with atomic transaction
        with transaction.atomic():
            # Find the highest sequence number for this district + year
            prefix = f"UC-{district_code}-{year}-"
            last_farmer = (
                Farmer.all_objects.filter(farmer_id_display__startswith=prefix)
                .order_by("-farmer_id_display")
                .first()
            )

            if last_farmer and last_farmer.farmer_id_display:
                # Extract the sequence number from the last ID
                try:
                    last_sequence = int(last_farmer.farmer_id_display.split("-")[-1])
                    next_sequence = last_sequence + 1
                except (ValueError, IndexError):
                    next_sequence = 1
            else:
                next_sequence = 1

            # Format as 5-digit number
            sequence_str = str(next_sequence).zfill(5)
            new_id = f"UC-{district_code}-{year}-{sequence_str}"

            # Check for collision (very unlikely but handle it)
            collision_check = 0
            while Farmer.all_objects.filter(farmer_id_display=new_id).exists():
                collision_check += 1
                next_sequence += 1
                sequence_str = str(next_sequence).zfill(5)
                new_id = f"UC-{district_code}-{year}-{sequence_str}"
                if collision_check > 100:
                    # Safety break
                    raise ValueError(
                        f"Unable to generate unique farmer ID after 100 attempts for {prefix}"
                    )

            return new_id

    def save(self, *args, **kwargs):
        if self.camp_id:
            self._sync_location_scope_from_camp()

        # Generate farmer_id_display on first save only (when no ID exists)
        if not self.farmer_id_display:
            self.farmer_id_display = self._generate_farmer_id_display()

        if self.total_land_ha and self.total_land_ha != self.total_land_hectares:
            self.total_land_hectares = self.total_land_ha
        elif self.total_land_hectares and not self.total_land_ha:
            self.total_land_ha = self.total_land_hectares

        if self.cultivated_ha and self.cultivated_ha != self.cultivated_hectares:
            self.cultivated_hectares = self.cultivated_ha
        elif self.cultivated_hectares and not self.cultivated_ha:
            self.cultivated_ha = self.cultivated_hectares

        super().save(*args, **kwargs)

    def _sync_location_scope_from_camp(self):
        camp = self.camp
        if camp is None and self.camp_id:
            camp = (
                Camp.objects.select_related("district", "district__province")
                .filter(pk=self.camp_id)
                .first()
            )
        if camp is None:
            return

        district = getattr(camp, "district", None)
        province = getattr(district, "province", None)

        self.camp = camp
        self.camp_extension = camp.name
        self.district_ref = district
        self.district_text = getattr(district, "name", "") or ""
        self.province = getattr(province, "name", "") or ""

    def soft_delete(self):
        self.is_deleted = True
        self.save(update_fields=["is_deleted", "updated_at"])

    def restore(self):
        self.is_deleted = False
        self.save(update_fields=["is_deleted", "updated_at"])


class FarmerNominee(models.Model):
    """A person authorised by a primary farmer to hand over produce or receive payments."""

    TERMS_ACCEPTANCE_METHOD_OFFICER_WITNESSED = "officer_witnessed"

    TERMS_ACCEPTANCE_METHOD_CHOICES = [
        (TERMS_ACCEPTANCE_METHOD_OFFICER_WITNESSED, "Extension officer witnessed"),
    ]

    class Status(models.TextChoices):
        PENDING_VERIFICATION = "PENDING_VERIFICATION", "Pending Verification"
        ACTIVE = "ACTIVE", "Active"
        REVOKED = "REVOKED", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey(
        Farmer,
        on_delete=models.CASCADE,
        related_name="nominees",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="nominee_profile",
        help_text="Restricted farmer-role account used by this nominee to sign in.",
    )
    full_name = models.CharField(max_length=200)
    nrc_number = models.CharField(max_length=20, db_index=True)
    phone_number = models.CharField(max_length=15)
    relationship = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    face_template = models.JSONField(
        default=dict,
        blank=True,
        help_text="Encrypted 512-dim facial embedding for nominee identity verification.",
    )
    can_deliver_crop = models.BooleanField(
        default=False,
        help_text="Nominee is authorised to hand over produce to buyers on behalf of the farmer.",
    )
    can_receive_payment = models.BooleanField(
        default=False,
        help_text="Payment should be routed to the nominee's account instead of the farmer's.",
    )
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING_VERIFICATION,
    )
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registered_nominees",
        help_text="Extension officer who registered this nominee (null if self-service).",
    )
    farmer_authorized_at = models.DateTimeField(null=True, blank=True)
    farmer_authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="farmer_nominee_authorizations",
    )
    nominee_terms_accepted_at = models.DateTimeField(null=True, blank=True)
    nominee_terms_accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="witnessed_nominee_terms_acceptances",
    )
    terms_version = models.CharField(max_length=40, blank=True, default="")
    terms_acceptance_method = models.CharField(
        max_length=30,
        choices=TERMS_ACCEPTANCE_METHOD_CHOICES,
        blank=True,
        default="",
    )
    identity_verified_at = models.DateTimeField(null=True, blank=True)
    season_code = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Marketing season this nominee is active for, e.g. 2026/27.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "farmers_nominee"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["farmer", "nrc_number"],
                condition=~Q(status="REVOKED"),
                name="unique_active_nominee_nrc_per_farmer",
            ),
        ]
        indexes = [
            models.Index(fields=["farmer", "status"], name="idx_nominee_farmer_status"),
            models.Index(fields=["nrc_number"], name="idx_nominee_nrc"),
            models.Index(fields=["season_code"], name="idx_nominee_season"),
        ]

    def __str__(self):
        return f"{self.full_name} → {self.farmer.full_name} ({self.status})"

    def activate(self):
        if not self.can_activate:
            raise ValueError("Nominee requires farmer authorization and witnessed terms acceptance before activation.")
        self.status = self.Status.ACTIVE
        self.save(update_fields=["status", "updated_at"])

    def revoke(self):
        self.status = self.Status.REVOKED
        self.save(update_fields=["status", "updated_at"])

    @property
    def has_farmer_authorization(self):
        return bool(self.farmer_authorized_at)

    @property
    def has_nominee_terms_acceptance(self):
        return bool(self.nominee_terms_accepted_at)

    @property
    def can_activate(self):
        return self.has_farmer_authorization and self.has_nominee_terms_acceptance

    @property
    def permission_summary(self):
        permissions = []
        if self.can_deliver_crop:
            permissions.append("hand_over_produce")
        if self.can_receive_payment:
            permissions.append("collect_payments")
        return permissions

    def record_farmer_authorization(self, actor):
        self.farmer_authorized_at = timezone.now()
        self.farmer_authorized_by = actor
        self.save(update_fields=["farmer_authorized_at", "farmer_authorized_by", "updated_at"])

    def record_witnessed_terms(self, actor, *, terms_version="nominee-v1", identity_verified=False):
        self.nominee_terms_accepted_at = timezone.now()
        self.nominee_terms_accepted_by = actor
        self.terms_version = terms_version or "nominee-v1"
        self.terms_acceptance_method = self.TERMS_ACCEPTANCE_METHOD_OFFICER_WITNESSED
        update_fields = [
            "nominee_terms_accepted_at",
            "nominee_terms_accepted_by",
            "terms_version",
            "terms_acceptance_method",
            "updated_at",
        ]
        if identity_verified:
            self.identity_verified_at = self.nominee_terms_accepted_at
            update_fields.append("identity_verified_at")
        self.save(update_fields=update_fields)

    @classmethod
    def active_for_farmer(cls, farmer, season_code=None):
        """Return all active nominees for a farmer (optionally filtered by season)."""
        qs = cls.objects.filter(farmer=farmer, status=cls.Status.ACTIVE)
        if season_code:
            qs = qs.filter(season_code=season_code)
        return qs

    @classmethod
    def count_active(cls, farmer, season_code=None):
        """Count active nominees for a farmer."""
        return cls.active_for_farmer(farmer, season_code).count()

    @classmethod
    def count_non_revoked(cls, farmer, season_code=None, exclude_id=None):
        """Count pending or active nominee slots for a farmer."""
        qs = cls.objects.filter(farmer=farmer).exclude(status=cls.Status.REVOKED)
        if season_code:
            qs = qs.filter(season_code=season_code)
        if exclude_id:
            qs = qs.exclude(pk=exclude_id)
        return qs.count()
