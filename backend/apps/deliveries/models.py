"""Produce collection, transport and delivery.

Farmers request deliveries in the app; drivers (role ``driver``) record progress;
administrators and authorised extension officers coordinate them in the operations
workspace (``/api/v1/operations/``).

Payment for produce and for transport stays outside the platform, as in the
marketplace. Transport cost and who pays it are recorded so staff can coordinate;
nothing here collects or approves a payment.
"""
import secrets
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I: read aloud over the phone


def private_storage():
    return FileSystemStorage(location=settings.BASE_DIR / 'private_media' / 'delivery_documents', base_url=None)


def document_path(instance, filename):
    return f'{instance.delivery_id}/{uuid.uuid4().hex}'


def generate_delivery_reference() -> str:
    return "DL-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))


class Transporter(models.Model):
    """A transport or cold-storage business, cooperative vehicle or individual vehicle owner."""

    class Kind(models.TextChoices):
        COMPANY = "COMPANY", "Transport company"
        INDIVIDUAL = "INDIVIDUAL", "Individual vehicle owner"
        COOPERATIVE = "COOPERATIVE", "Cooperative vehicle"
        COLD_CHAIN = "COLD_CHAIN", "Cold-chain provider"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.COMPANY)
    contact_name = models.CharField(max_length=150, blank=True)
    phone_number = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    registration_number = models.CharField(max_length=60, blank=True, help_text="PACRA or other registration, if any.")
    offers_cold_chain = models.BooleanField(default=False)
    service_area = models.CharField(max_length=200, blank=True, help_text="Districts or routes covered.")
    province = models.CharField(max_length=50, blank=True)
    district = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class DriverProfile(models.Model):
    """Vehicle and employer details for a user with the ``driver`` role."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='driver_profile')
    transporter = models.ForeignKey(Transporter, null=True, blank=True, on_delete=models.SET_NULL, related_name='drivers')
    licence_number = models.CharField(max_length=40, blank=True)
    vehicle_registration = models.CharField(max_length=20, blank=True)
    vehicle_description = models.CharField(max_length=120, blank=True, help_text="e.g. 3-tonne canter, refrigerated")
    vehicle_capacity_kg = models.PositiveIntegerField(null=True, blank=True)
    has_refrigeration = models.BooleanField(default=False)
    is_available = models.BooleanField(default=True, help_text="Staff can mark a driver unavailable for new assignments.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Driver profile for {self.user_id}"


class Delivery(models.Model):
    class Status(models.TextChoices):
        REQUESTED = 'REQUESTED', 'Requested'
        ASSIGNED = 'ASSIGNED', 'Assigned'
        COLLECTED = 'COLLECTED', 'Collected'
        IN_TRANSIT = 'IN_TRANSIT', 'In transit'
        DELIVERED = 'DELIVERED', 'Delivered'
        CANCELLED = 'CANCELLED', 'Cancelled'

    ACTIVE_STATUSES = ('REQUESTED', 'ASSIGNED', 'COLLECTED', 'IN_TRANSIT')
    MOVING_STATUSES = ('COLLECTED', 'IN_TRANSIT')
    TIMESTAMP_FIELDS = {
        'ASSIGNED': 'assigned_at',
        'COLLECTED': 'collected_at',
        'IN_TRANSIT': 'in_transit_at',
        'DELIVERED': 'delivered_at',
        'CANCELLED': 'cancelled_at',
    }

    class CostPayer(models.TextChoices):
        FARMER = 'FARMER', 'Farmer'
        BUYER = 'BUYER', 'Buyer'
        SHARED = 'SHARED', 'Shared between farmer and buyer'
        OTHER = 'OTHER', 'Other party (see notes)'
        NOT_AGREED = 'NOT_AGREED', 'Not yet agreed'

    class Channel(models.TextChoices):
        FARMER_APP = 'FARMER_APP', 'Farmer app'
        ADMIN_WEB = 'ADMIN_WEB', 'Operations web app'
        OFFICER = 'OFFICER', 'Extension officer on behalf of farmer'
        PHONE = 'PHONE', 'Phone call to staff'

    class ColdChainProviderRole(models.TextChoices):
        STORAGE = 'STORAGE', 'Cold storage'
        TRANSPORT = 'TRANSPORT', 'Refrigerated transport'
        BOTH = 'BOTH', 'Storage and transport'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey('farmers.Farmer', on_delete=models.PROTECT, related_name='delivery_requests')
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='assigned_deliveries')
    produce = models.CharField(max_length=100)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    unit = models.CharField(max_length=30)
    pickup = models.CharField(max_length=250)
    destination = models.CharField(max_length=250)
    pickup_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-85), MaxValueValidator(85)],
    )
    pickup_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    destination_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-85), MaxValueValidator(85)],
    )
    destination_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    preferred_date = models.DateField(null=True, blank=True)
    buyer_name = models.CharField(max_length=150, blank=True)
    buyer_phone = models.CharField(max_length=30, blank=True)
    cold_chain_required = models.BooleanField(default=False)
    min_temperature = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    max_temperature = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # ── Operations workspace fields (all optional so app-created requests keep working) ──
    reference_code = models.CharField(max_length=12, unique=True, null=True, blank=True, editable=False)
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name='deliveries_as_buyer', help_text="Buyer account receiving the produce, if on the platform.",
    )
    inquiry = models.ForeignKey(
        'marketplace.ListingInquiry', null=True, blank=True, on_delete=models.PROTECT,
        related_name='deliveries', help_text="The marketplace deal this delivery fulfils, if any.",
    )
    collection_province = models.CharField(max_length=50, blank=True)
    collection_district = models.CharField(max_length=80, blank=True)
    delivery_province = models.CharField(max_length=50, blank=True)
    delivery_district = models.CharField(max_length=80, blank=True)
    requested_delivery_date = models.DateField(null=True, blank=True)
    transport_cost_zmw = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))],
        help_text="Agreed or quoted transport cost. Recorded only; not collected by the platform.",
    )
    cost_payer = models.CharField(max_length=12, choices=CostPayer.choices, default=CostPayer.NOT_AGREED)
    transporter = models.ForeignKey(Transporter, null=True, blank=True, on_delete=models.PROTECT, related_name='deliveries')
    channel = models.CharField(max_length=12, choices=Channel.choices, default=Channel.FARMER_APP)
    notes = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_deliveries'
    )
    cold_chain_provider = models.ForeignKey(
        Transporter, null=True, blank=True, on_delete=models.SET_NULL, related_name='cold_chain_deliveries'
    )
    cold_chain_provider_role = models.CharField(max_length=10, choices=ColdChainProviderRole.choices, blank=True)
    reading_interval_minutes = models.PositiveIntegerField(
        default=120, validators=[MinValueValidator(5)],
        help_text="While moving, flag a missing reading when none is recorded within this interval.",
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    collected_at = models.DateTimeField(null=True, blank=True)
    in_transit_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'preferred_date'], name='idx_delivery_status_date'),
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._loaded_status = None

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._loaded_status = instance.__dict__.get('status')
        return instance

    def __str__(self):
        return f"{self.reference_code or self.pk} {self.produce} ({self.status})"

    def save(self, *args, **kwargs):
        """Every status change, from any path (app, driver, Django admin, operations), lands on the timeline."""
        creating = self._state.adding
        if not self.reference_code:
            code = generate_delivery_reference()
            while Delivery.objects.filter(reference_code=code).exists():
                code = generate_delivery_reference()
            self.reference_code = code
        if not self.collection_district and self.farmer_id:
            self.collection_district = self.farmer.district_name
            self.collection_province = self.collection_province or self.farmer.province_name
        previous = self._loaded_status
        changed = not creating and previous is not None and previous != self.status
        event_time = getattr(self, '_event_occurred_at', None) or timezone.now()
        if (creating or changed) and self.status in self.TIMESTAMP_FIELDS:
            field = self.TIMESTAMP_FIELDS[self.status]
            if getattr(self, field) is None or changed:
                setattr(self, field, event_time)
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = list(set(update_fields) | {field, 'reference_code'})
        super().save(*args, **kwargs)
        if creating or changed:
            DeliveryEvent.objects.create(
                delivery=self,
                kind=DeliveryEvent.Kind.STATUS,
                from_status='' if creating else (previous or ''),
                to_status=self.status,
                message=getattr(self, '_event_message', '') or (
                    f"Delivery requested via {self.get_channel_display().lower()}." if creating
                    else f"Status changed to {self.get_status_display().lower()}."
                ),
                actor=getattr(self, '_event_actor', None),
                actor_role=getattr(getattr(self, '_event_actor', None), 'role', '') or '',
                on_behalf_of_farmer=bool(getattr(self, '_event_on_behalf', False)),
                occurred_at=event_time,
            )
        for attr in ('_event_message', '_event_actor', '_event_on_behalf', '_event_occurred_at'):
            if hasattr(self, attr):
                delattr(self, attr)
        self._loaded_status = self.status

    @property
    def has_temperature_range(self):
        return self.min_temperature is not None and self.max_temperature is not None


class DeliveryDocument(models.Model):
    """A POD or a copy of a PRCN (Produce Receipt and Certification Note).

    Uploading a PRCN copy records that the document is held. It does not issue a
    PRCN, certify produce, or approve any payment.
    """

    class Kind(models.TextChoices):
        POD = 'POD', 'Proof of delivery'
        PRCN = 'PRCN', 'Produce receipt and certification note'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='documents')
    kind = models.CharField(max_length=4, choices=Kind.choices)
    reference = models.CharField(max_length=100, blank=True)
    file = models.FileField(storage=private_storage, upload_to=document_path)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    # Operations metadata; blank for older uploads from the app.
    issued_by = models.CharField(max_length=150, blank=True, help_text="Issuer as written on the original.")
    original_filename = models.CharField(max_length=200, blank=True)
    content_type = models.CharField(max_length=60, blank=True)
    size_bytes = models.PositiveIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    notes = models.CharField(max_length=300, blank=True)


class DeliveryEvent(models.Model):
    """One entry in a delivery's timeline. Append-only."""

    class Kind(models.TextChoices):
        STATUS = 'STATUS', 'Status change'
        ASSIGNMENT = 'ASSIGNMENT', 'Driver assignment'
        DOCUMENT = 'DOCUMENT', 'Document uploaded'
        READING = 'READING', 'Temperature reading'
        CONSENT = 'CONSENT', 'Farmer consent recorded'
        NOTE = 'NOTE', 'Note'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    message = models.CharField(max_length=500)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='delivery_events')
    actor_role = models.CharField(max_length=40, blank=True)
    on_behalf_of_farmer = models.BooleanField(default=False, help_text="An extension officer acted for the farmer.")
    occurred_at = models.DateTimeField(help_text="When it happened; may be earlier than when it was recorded.")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['occurred_at', 'recorded_at']


class TemperatureReading(models.Model):
    """A temperature someone read and entered. Not verified sensor telemetry."""

    class Source(models.TextChoices):
        DRIVER_REPORTED = 'DRIVER_REPORTED', 'Reported by driver'
        PROVIDER_REPORTED = 'PROVIDER_REPORTED', 'Reported by cold-chain provider'
        STAFF_OBSERVED = 'STAFF_OBSERVED', 'Read by staff or officer on site'
        LOGGER_TRANSCRIBED = 'LOGGER_TRANSCRIBED', 'Copied from a data logger display or printout'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='temperature_readings')
    temperature_c = models.DecimalField(max_digits=5, decimal_places=1)
    read_at = models.DateTimeField()
    source = models.CharField(max_length=20, choices=Source.choices)
    location_note = models.CharField(max_length=120, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['read_at']


class FarmerConsent(models.Model):
    """A farmer's consent for an extension officer to act for them on a delivery."""

    class Method(models.TextChoices):
        IN_PERSON_VERBAL = 'IN_PERSON_VERBAL', 'Verbal, in person with the officer'
        IN_PERSON_SIGNED = 'IN_PERSON_SIGNED', 'Signed or thumb-printed paper form'
        PHONE_CALL = 'PHONE_CALL', 'Phone call with the officer'

    class Scope(models.TextChoices):
        CREATE_REQUEST = 'CREATE_REQUEST', 'Arrange collection and delivery of this produce'
        SHARE_CONTACT = 'SHARE_CONTACT', 'Share phone number with driver and buyer'
        CONFIRM_HANDOVER = 'CONFIRM_HANDOVER', 'Confirm handover of produce to the driver'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='consents')
    farmer = models.ForeignKey('farmers.Farmer', on_delete=models.PROTECT, related_name='delivery_consents')
    officer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='recorded_delivery_consents')
    method = models.CharField(max_length=20, choices=Method.choices)
    scopes = models.JSONField(default=list)
    statement_read = models.TextField(help_text="The words read or shown to the farmer.")
    language = models.CharField(max_length=8, default='en')
    consent_given_at = models.DateTimeField()
    sms_confirmation = models.ForeignKey(
        'notifications.NotificationLog', null=True, blank=True, on_delete=models.SET_NULL, related_name='+'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-consent_given_at']


class DeliveryNotification(models.Model):
    """Links an SMS about a delivery to the notification log so staff can see its status."""

    class Purpose(models.TextChoices):
        STATUS_UPDATE = 'STATUS_UPDATE', 'Status update'
        ASSIGNMENT = 'ASSIGNMENT', 'Driver assignment'
        CONSENT_CONFIRMATION = 'CONSENT_CONFIRMATION', 'Consent confirmation'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='notifications')
    notification = models.ForeignKey('notifications.NotificationLog', on_delete=models.CASCADE, related_name='delivery_links')
    recipient_role = models.CharField(max_length=10)
    purpose = models.CharField(max_length=24, choices=Purpose.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
