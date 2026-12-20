"""Marketplace API serializers."""
from __future__ import annotations

from decimal import Decimal
from rest_framework import serializers
from .offers import terms

from apps.authentication.services import normalize_phone_number

from .models import BuyerProfile, ListingInquiry, ListingReport, ProduceListing, Rating
from .services import RatingService


def _public_farmer_name(farmer) -> str:
    """First name and last initial: enough to recognise a seller without exposing identity."""
    first = (farmer.first_name or "").strip()
    last = (farmer.last_name or "").strip()
    return f"{first} {last[:1]}.".strip() if last else first


class ListingSerializer(serializers.ModelSerializer):
    """Public listing view. Never includes the farmer's phone number."""

    unit_display = serializers.CharField(source="get_unit_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    total_value_zmw = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    seller = serializers.SerializerMethodField()
    inquiry_count = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = ProduceListing
        fields = [
            "id", "reference_code", "produce_name", "crop_type", "description",
            "quantity", "unit", "unit_display", "price_zmw", "total_value_zmw",
            "province", "district_text", "district", "location_note",
            "meeting_lat", "meeting_lng", "available_from", "expires_at", "status", "status_display", "source",
            "seller", "inquiry_count", "is_mine", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_seller(self, obj) -> dict:
        farmer = obj.farmer
        rating = (
            RatingService.summary_for(farmer.user_id)
            if farmer.user_id
            else {"average": None, "count": 0}
        )
        return {
            "name": _public_farmer_name(farmer),
            "is_verified": bool(farmer.is_verified),
            "cooperative": farmer.cooperative_name or "",
            "rating_average": rating["average"],
            "rating_count": rating["count"],
        }

    def get_inquiry_count(self, obj) -> int:
        return obj.inquiries.count()

    def get_is_mine(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return bool(user and obj.farmer.user_id and obj.farmer.user_id == getattr(user, "id", None))


class MeetingPointSerializer(serializers.Serializer):
    meeting_lat = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-85, max_value=85, required=False, allow_null=True)
    meeting_lng = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)

    def validate(self, attrs):
        if ("meeting_lat" in attrs) != ("meeting_lng" in attrs) or (attrs.get("meeting_lat") is None) != (attrs.get("meeting_lng") is None):
            raise serializers.ValidationError("Choose a complete meeting point.")
        return attrs


class ListingCreateSerializer(MeetingPointSerializer):
    produce_name = serializers.CharField(max_length=100)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    unit = serializers.ChoiceField(choices=ProduceListing.Unit.choices)
    price_zmw = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    description = serializers.CharField(required=False, allow_blank=True)
    location_note = serializers.CharField(required=False, allow_blank=True, max_length=160)
    crop_type = serializers.UUIDField(required=False, allow_null=True)
    available_from = serializers.DateField(required=False)
    share_contact_consent = serializers.BooleanField(
        help_text="The farmer agrees that their phone number is shared with buyers who enquire."
    )
    farmer_id = serializers.UUIDField(
        required=False,
        help_text="Extension officers only: the farmer this listing is posted for.",
    )


class ListingUpdateSerializer(MeetingPointSerializer):
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False)
    unit = serializers.ChoiceField(choices=ProduceListing.Unit.choices, required=False)
    price_zmw = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    location_note = serializers.CharField(required=False, allow_blank=True, max_length=160)
    available_from = serializers.DateField(required=False)


class ListingRemoveSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class ListingReportCreateSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=ListingReport.Reason.choices)
    details = serializers.CharField(required=False, allow_blank=True, max_length=300)


class ListingReportSerializer(serializers.ModelSerializer):
    listing_reference = serializers.CharField(source="listing.reference_code", read_only=True)
    listing_produce = serializers.CharField(source="listing.produce_name", read_only=True)
    listing_status = serializers.CharField(source="listing.status", read_only=True)
    reporter_name = serializers.CharField(source="reporter.full_name", read_only=True)

    class Meta:
        model = ListingReport
        fields = [
            "id", "listing", "listing_reference", "listing_produce", "listing_status",
            "reporter", "reporter_name", "reason", "details", "status",
            "resolved_by", "resolved_at", "created_at",
        ]
        read_only_fields = fields


class AcceptanceSerializer(serializers.Serializer):
    quote = serializers.UUIDField(required=False, allow_null=True)


class QuoteSerializer(serializers.Serializer):
    inquiry = serializers.UUIDField()
    fee = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))


class InquiryCreateSerializer(serializers.Serializer):
    offer_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False)
    pickup_date = serializers.DateField(required=False)
    destination = serializers.CharField(max_length=150, allow_blank=True, required=False)
    message = serializers.CharField(required=False, allow_blank=True, max_length=300)
    quantity_wanted = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True
    )


class InquirySerializer(serializers.ModelSerializer):
    """Inquiry view. Each side sees the other's phone number: that is the point of an inquiry."""

    listing_reference = serializers.CharField(source="listing.reference_code", read_only=True)
    listing_produce = serializers.CharField(source="listing.produce_name", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    farmer_contact = serializers.SerializerMethodField()
    buyer_contact = serializers.SerializerMethodField()
    can_rate = serializers.SerializerMethodField()
    terms = serializers.SerializerMethodField()

    def get_terms(self, obj):
        return terms(obj)

    class Meta:
        model = ListingInquiry
        fields = [
            "id", "listing", "listing_reference", "listing_produce",
            "offer_price", "pickup_date", "destination", "terms", "accepted_at", "received_at",
            "message", "quantity_wanted", "status", "status_display",
            "farmer_contact", "buyer_contact", "can_rate",
            "farmer_notified_at", "responded_at", "completed_at", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_farmer_contact(self, obj) -> dict:
        farmer = obj.listing.farmer
        return {
            "name": farmer.full_name,
            "phone_number": farmer.phone_number,
            "district": obj.listing.district_text,
            "location_note": obj.listing.location_note,
        }

    def get_buyer_contact(self, obj) -> dict:
        profile = getattr(obj.buyer, "buyer_profile", None)
        return {
            "name": getattr(profile, "display_name", "") or obj.buyer.full_name,
            "phone_number": obj.buyer.phone_number,
            "buyer_type": getattr(profile, "buyer_type", ""),
        }

    def get_can_rate(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or obj.status != ListingInquiry.Status.COMPLETED:
            return False
        return not obj.ratings.filter(rater_id=user.id).exists()


class RatingCreateSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=300)


class RatingSerializer(serializers.ModelSerializer):
    rater_name = serializers.SerializerMethodField()

    class Meta:
        model = Rating
        fields = ["id", "inquiry", "rater", "rater_name", "ratee", "score", "comment", "created_at"]
        read_only_fields = fields

    def get_rater_name(self, obj) -> str:
        name = (obj.rater.full_name or "").split()
        return name[0] if name else ""


class BuyerProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    rating = serializers.SerializerMethodField()

    class Meta:
        model = BuyerProfile
        fields = [
            "id", "full_name", "phone_number", "buyer_type", "organisation_name",
            "province", "district_text", "district", "area",
            "terms_accepted_at", "contact_consent_at", "rating", "created_at",
        ]
        read_only_fields = [
            "id", "full_name", "phone_number", "terms_accepted_at", "contact_consent_at",
            "rating", "created_at",
        ]

    def get_rating(self, obj) -> dict:
        return RatingService.summary_for(obj.user_id)


class BuyerSignupSerializer(serializers.Serializer):
    """Public buyer registration, sent after the phone number is verified by OTP."""

    phone_number = serializers.CharField(max_length=15)
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True)
    buyer_type = serializers.ChoiceField(choices=BuyerProfile.BuyerType.choices)
    organisation_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    province = serializers.CharField(required=False, allow_blank=True, max_length=50)
    district = serializers.CharField(required=False, allow_blank=True, max_length=80)
    district_id = serializers.UUIDField(required=False, allow_null=True)
    area = serializers.CharField(required=False, allow_blank=True, max_length=120)
    accepts_terms = serializers.BooleanField()
    share_contact_consent = serializers.BooleanField()

    def validate_phone_number(self, value):
        normalized = normalize_phone_number(value)
        if not normalized.startswith("+") or not normalized[1:].isdigit():
            raise serializers.ValidationError(
                "Phone number must be in international format, e.g. +260XXXXXXXXX."
            )
        return normalized
