"""Serializers for the operations workspace (/api/v1/operations/)."""
from __future__ import annotations

from rest_framework import serializers

from apps.authentication.models import User
from apps.farmers.models import Farmer
from apps.marketplace.models import BuyerProfile, ListingInquiry

from . import services
from .models import (
    Delivery,
    DeliveryDocument,
    DeliveryEvent,
    DeliveryNotification,
    DriverProfile,
    FarmerConsent,
    TemperatureReading,
    Transporter,
)
from .permissions import ACCESS_ADMIN, operations_access

PRCN_NOTICE = (
    "This is an uploaded copy of a Produce Receipt and Certification Note. Uploading it does not "
    "issue a PRCN, certify the produce, or approve any payment."
)
READINGS_NOTICE = (
    "Temperatures here were read and entered by people. They are spot checks, not verified "
    "continuous monitoring."
)


def _name(user):
    return getattr(user, "full_name", None) if user else None


def mask_phone(phone: str) -> str:
    phone = phone or ""
    return f"{phone[:6]}…{phone[-3:]}" if len(phone) > 9 else phone


# ── Directory ───────────────────────────────────────────────────────


class TransporterSerializer(serializers.ModelSerializer):
    driver_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Transporter
        fields = [
            "id", "name", "kind", "contact_name", "phone_number", "email", "registration_number",
            "offers_cold_chain", "service_area", "province", "district", "notes", "is_active",
            "driver_count", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "driver_count", "created_at", "updated_at"]


class DriverProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = DriverProfile
        fields = [
            "transporter", "licence_number", "vehicle_registration", "vehicle_description",
            "vehicle_capacity_kg", "has_refrigeration", "is_available",
        ]


class DriverRecordSerializer(serializers.ModelSerializer):
    """A user with the driver role, plus their vehicle profile if one has been recorded."""

    profile = serializers.SerializerMethodField()
    transporter_name = serializers.SerializerMethodField()
    active_deliveries = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = User
        fields = [
            "id", "full_name", "phone_number", "email", "province", "district", "is_active",
            "profile", "transporter_name", "active_deliveries",
        ]

    def get_profile(self, obj):
        profile = getattr(obj, "driver_profile", None)
        return DriverProfileSerializer(profile).data if profile else None

    def get_transporter_name(self, obj):
        profile = getattr(obj, "driver_profile", None)
        return profile.transporter.name if profile and profile.transporter_id else None


class FarmerRecordSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    province = serializers.CharField(source="province_name", read_only=True)
    district = serializers.CharField(source="district_name", read_only=True)
    camp = serializers.CharField(source="camp_name", read_only=True)
    farmer_id = serializers.CharField(source="farmer_id_display", read_only=True)

    class Meta:
        model = Farmer
        fields = [
            "id", "farmer_id", "full_name", "first_name", "last_name", "phone_number", "province",
            "district", "camp", "village", "primary_crop", "is_verified", "verification_status",
            "preferred_language",
        ]


class BuyerRecordSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    display_name = serializers.CharField(read_only=True)
    buyer_type_label = serializers.CharField(source="get_buyer_type_display", read_only=True)

    class Meta:
        model = BuyerProfile
        fields = [
            "id", "user_id", "display_name", "full_name", "phone_number", "buyer_type", "buyer_type_label",
            "organisation_name", "province", "district_text", "area", "created_at",
        ]


class MarketplaceDealSerializer(serializers.ModelSerializer):
    listing_reference = serializers.CharField(source="listing.reference_code")
    produce_name = serializers.CharField(source="listing.produce_name")
    unit = serializers.CharField(source="listing.get_unit_display")
    listing_quantity = serializers.DecimalField(source="listing.quantity", max_digits=12, decimal_places=2)
    buyer_id = serializers.UUIDField(source="buyer.id")
    buyer_name = serializers.CharField(source="buyer.full_name")

    class Meta:
        model = ListingInquiry
        fields = [
            "id", "status", "listing_reference", "produce_name", "unit", "listing_quantity",
            "quantity_wanted", "buyer_id", "buyer_name", "created_at", "completed_at",
        ]


# ── Delivery parts ──────────────────────────────────────────────────


class DeliveryEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryEvent
        fields = [
            "id", "kind", "from_status", "to_status", "message", "actor_name", "actor_role",
            "on_behalf_of_farmer", "occurred_at", "recorded_at",
        ]

    def get_actor_name(self, obj):
        return _name(obj.actor)


class OpsDocumentSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    uploaded_by_name = serializers.SerializerMethodField()
    uploaded_by_role = serializers.CharField(source="uploaded_by.role", read_only=True)
    notice = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryDocument
        fields = [
            "id", "kind", "kind_label", "reference", "issued_by", "original_filename", "content_type",
            "size_bytes", "sha256", "notes", "uploaded_by_name", "uploaded_by_role", "created_at",
            "notice", "download_url",
        ]

    def get_uploaded_by_name(self, obj):
        return _name(obj.uploaded_by)

    def get_notice(self, obj):
        return PRCN_NOTICE if obj.kind == DeliveryDocument.Kind.PRCN else ""

    def get_download_url(self, obj):
        return f"/api/v1/operations/documents/{obj.id}/download/"


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    kind = serializers.ChoiceField(choices=DeliveryDocument.Kind.choices)
    reference = serializers.CharField(max_length=100)
    issued_by = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    acknowledge_copy_only = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        if attrs["kind"] == DeliveryDocument.Kind.PRCN and not attrs.get("acknowledge_copy_only"):
            raise serializers.ValidationError({
                "acknowledge_copy_only": "Confirm that this is a copy and that uploading it does not issue the PRCN or approve payment."
            })
        return attrs


class ColdChainSerializer(serializers.ModelSerializer):
    min_temperature = serializers.DecimalField(max_digits=5, decimal_places=2)
    max_temperature = serializers.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        model = Delivery
        fields = [
            "min_temperature", "max_temperature", "cold_chain_provider", "cold_chain_provider_role",
            "reading_interval_minutes",
        ]


class TemperatureReadingSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.SerializerMethodField()
    source_label = serializers.CharField(source="get_source_display", read_only=True)
    in_range = serializers.SerializerMethodField()
    verified = serializers.SerializerMethodField()

    class Meta:
        model = TemperatureReading
        fields = [
            "id", "temperature_c", "read_at", "source", "source_label", "location_note",
            "recorded_by_name", "recorded_at", "in_range", "verified",
        ]
        read_only_fields = ["id", "source_label", "recorded_by_name", "recorded_at", "in_range", "verified"]

    def get_recorded_by_name(self, obj):
        return _name(obj.recorded_by)

    def get_in_range(self, obj):
        d = obj.delivery
        if not d.has_temperature_range:
            return None
        return d.min_temperature <= obj.temperature_c <= d.max_temperature

    def get_verified(self, obj):
        return False  # No sensor integration exists: every reading is entered by a person.


class ConsentInputSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=FarmerConsent.Method.choices)
    scopes = serializers.ListField(child=serializers.ChoiceField(choices=FarmerConsent.Scope.choices), min_length=1)
    statement_read = serializers.CharField(max_length=1000)
    consent_given_at = serializers.DateTimeField()
    language = serializers.ChoiceField(choices=["en", "bem", "nya", "ton", "loz", "kao", "lun", "lue"], default="en")
    send_sms = serializers.BooleanField(default=True)


class FarmerConsentSerializer(serializers.ModelSerializer):
    officer_name = serializers.CharField(source="officer.full_name", read_only=True)
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    sms_status = serializers.CharField(source="sms_confirmation.status", read_only=True, default=None)

    class Meta:
        model = FarmerConsent
        fields = [
            "id", "method", "method_label", "scopes", "statement_read", "language", "consent_given_at",
            "officer_name", "sms_status", "created_at",
        ]


class DeliveryNotificationSerializer(serializers.ModelSerializer):
    channel = serializers.CharField(source="notification.channel")
    status = serializers.CharField(source="notification.status")
    recipient_phone = serializers.SerializerMethodField()
    body = serializers.CharField(source="notification.body")
    sent_at = serializers.DateTimeField(source="notification.sent_at")
    provider_reason = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryNotification
        fields = ["id", "recipient_role", "purpose", "channel", "status", "recipient_phone", "body", "sent_at", "provider_reason", "created_at"]

    def get_recipient_phone(self, obj):
        return mask_phone(obj.notification.recipient_phone)

    def get_provider_reason(self, obj):
        response = obj.notification.provider_response or {}
        return response.get("reason") or ("Provider error" if response.get("error") else "")


# ── Delivery ────────────────────────────────────────────────────────


class DeliveryListSerializer(serializers.ModelSerializer):
    farmer_name = serializers.CharField(source="farmer.full_name", read_only=True)
    recipient = serializers.SerializerMethodField()
    driver_name = serializers.CharField(source="driver.full_name", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    alerts = serializers.SerializerMethodField()

    class Meta:
        model = Delivery
        fields = [
            "id", "reference_code", "status", "status_label", "farmer", "farmer_name", "recipient",
            "produce", "quantity", "unit", "collection_district", "delivery_district", "pickup", "destination",
            "preferred_date", "requested_delivery_date", "driver_name", "cold_chain_required", "channel",
            "alerts", "created_at", "updated_at",
        ]

    def get_recipient(self, obj):
        if obj.buyer_id:
            profile = getattr(obj.buyer, "buyer_profile", None)
            return profile.display_name if profile else obj.buyer.full_name
        return obj.buyer_name or None

    def get_alerts(self, obj):
        return services.delivery_alerts(obj)


class DeliveryDetailSerializer(DeliveryListSerializer):
    farmer_phone = serializers.CharField(source="farmer.phone_number", read_only=True)
    recipient_phone = serializers.SerializerMethodField()
    driver_phone = serializers.CharField(source="driver.phone_number", read_only=True, default=None)
    vehicle = serializers.SerializerMethodField()
    transporter_name = serializers.CharField(source="transporter.name", read_only=True, default=None)
    cold_chain_provider_name = serializers.CharField(source="cold_chain_provider.name", read_only=True, default=None)
    cost_payer_label = serializers.CharField(source="get_cost_payer_display", read_only=True)
    channel_label = serializers.CharField(source="get_channel_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    inquiry_summary = serializers.SerializerMethodField()
    events = DeliveryEventSerializer(many=True, read_only=True)
    documents = OpsDocumentSerializer(many=True, read_only=True)
    temperature_readings = TemperatureReadingSerializer(many=True, read_only=True)
    consents = FarmerConsentSerializer(many=True, read_only=True)
    notifications = DeliveryNotificationSerializer(many=True, read_only=True)
    allowed_transitions = serializers.SerializerMethodField()
    can_assign = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    notices = serializers.SerializerMethodField()
    unsupported = serializers.SerializerMethodField()

    class Meta(DeliveryListSerializer.Meta):
        fields = DeliveryListSerializer.Meta.fields + [
            "farmer_phone", "buyer", "buyer_name", "buyer_phone", "recipient_phone", "inquiry", "inquiry_summary",
            "collection_province", "delivery_province", "transport_cost_zmw", "cost_payer", "cost_payer_label",
            "driver", "driver_phone", "vehicle", "transporter", "transporter_name", "min_temperature",
            "max_temperature", "cold_chain_provider", "cold_chain_provider_name", "cold_chain_provider_role",
            "reading_interval_minutes", "channel_label", "notes", "cancellation_reason", "created_by_name",
            "assigned_at", "collected_at", "in_transit_at", "delivered_at", "cancelled_at", "events",
            "documents", "temperature_readings", "consents", "notifications", "allowed_transitions",
            "can_assign", "can_edit", "notices", "unsupported",
        ]

    def _user(self):
        return self.context["request"].user

    def get_recipient_phone(self, obj):
        return obj.buyer.phone_number if obj.buyer_id else (obj.buyer_phone or None)

    def get_vehicle(self, obj):
        profile = getattr(obj.driver, "driver_profile", None) if obj.driver_id else None
        if not profile:
            return None
        return {
            "registration": profile.vehicle_registration, "description": profile.vehicle_description,
            "has_refrigeration": profile.has_refrigeration,
        }

    def get_created_by_name(self, obj):
        return _name(obj.created_by) or (obj.farmer.full_name if obj.channel == Delivery.Channel.FARMER_APP else None)

    def get_inquiry_summary(self, obj):
        if not obj.inquiry_id:
            return None
        return {"id": str(obj.inquiry_id), "status": obj.inquiry.status, "listing_reference": obj.inquiry.listing.reference_code}

    def get_allowed_transitions(self, obj):
        return services.allowed_transitions(obj, self._user())

    def get_can_assign(self, obj):
        return operations_access(self._user()) == ACCESS_ADMIN and obj.status in Delivery.ACTIVE_STATUSES

    def get_can_edit(self, obj):
        user = self._user()
        return obj.status in services.EDITABLE_STATUSES and (
            operations_access(user) == ACCESS_ADMIN or obj.created_by_id == user.id
        )

    def get_notices(self, obj):
        return {"prcn": PRCN_NOTICE, "temperature": READINGS_NOTICE}

    def get_unsupported(self, obj):
        return {
            "ussd_status": "Farmers cannot yet check delivery status over USSD; the USSD menu has no delivery option.",
            "sms_delivery_receipts": "SMS status is what the gateway reported when sending. Handset delivery receipts are not collected.",
        }


class DeliveryCreateSerializer(serializers.ModelSerializer):
    farmer = serializers.PrimaryKeyRelatedField(queryset=Farmer.objects.filter(is_deleted=False))
    buyer = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role="buyer"), required=False, allow_null=True)
    inquiry = serializers.PrimaryKeyRelatedField(queryset=ListingInquiry.objects.select_related("listing"), required=False, allow_null=True)
    consent = ConsentInputSerializer(required=False, write_only=True)
    produce = serializers.CharField(max_length=100, required=False, allow_blank=True)
    unit = serializers.CharField(max_length=30, required=False, allow_blank=True)
    pickup = serializers.CharField(
        max_length=250, required=False, allow_blank=True,
        help_text="Defaults to the farmer's village, camp and district.",
    )

    class Meta:
        model = Delivery
        fields = [
            "farmer", "buyer", "inquiry", "buyer_name", "buyer_phone", "produce", "quantity", "unit",
            "pickup", "collection_province", "collection_district", "destination", "delivery_province",
            "delivery_district", "preferred_date", "requested_delivery_date", "transport_cost_zmw",
            "cost_payer", "cold_chain_required", "min_temperature", "max_temperature", "channel", "notes", "consent",
        ]


class DeliveryUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Delivery
        fields = [
            "buyer_name", "buyer_phone", "quantity", "unit", "pickup", "collection_province", "collection_district",
            "destination", "delivery_province", "delivery_district", "preferred_date", "requested_delivery_date",
            "transport_cost_zmw", "cost_payer", "cold_chain_required", "min_temperature", "max_temperature", "notes",
        ]


class AssignSerializer(serializers.Serializer):
    driver = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(role="driver").select_related("driver_profile__transporter"))
    transporter = serializers.PrimaryKeyRelatedField(queryset=Transporter.objects.filter(is_active=True), required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    notify = serializers.BooleanField(default=True)


class TransitionSerializer(serializers.Serializer):
    to_status = serializers.ChoiceField(choices=Delivery.Status.choices)
    occurred_at = serializers.DateTimeField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    notify = serializers.BooleanField(default=True)
