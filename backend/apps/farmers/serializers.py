"""Serializers for farmers app."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Camp, District, Farmer, Province, FarmerNominee
from .services import FarmerService


# ── Location serializers ────────────────────────────────────────────


class ProvinceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Province
        fields = ["id", "name", "code"]


class DistrictSerializer(serializers.ModelSerializer):
    province_name = serializers.CharField(source="province.name", read_only=True)

    class Meta:
        model = District
        fields = ["id", "name", "province_id", "province_name"]


class CampSerializer(serializers.ModelSerializer):
    district_name = serializers.CharField(source="district.name", read_only=True)
    province_name = serializers.CharField(
        source="district.province.name", read_only=True
    )

    class Meta:
        model = Camp
        fields = [
            "id",
            "name",
            "camp_code",
            "district_id",
            "district_name",
            "province_name",
            "approximate_centroid_lat",
            "approximate_centroid_lng",
        ]


# ── Farmer serializers ─────────────────────────────────────────────


class FarmerRegistrationValidationMixin:
    """Zambia-specific validation shared by all farmer registration serializers."""

    def validate_nrc_number(self, value):
        try:
            return FarmerService._validate_nrc(value)
        except Exception as exc:
            raise serializers.ValidationError("NRC format must be XXXXXX/XX/X") from exc

    def validate_nominee_nrc(self, value):
        if not value:
            return ""
        try:
            return FarmerService._validate_nrc(value)
        except Exception as exc:
            raise serializers.ValidationError("Nominee NRC format must be XXXXXX/XX/X") from exc

    def validate_phone_number(self, value):
        try:
            return FarmerService._normalize_zambian_phone(value, required=True)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_mobile_money_number(self, value):
        try:
            return FarmerService._normalize_zambian_phone(value, required=False)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_nominee_phone_number(self, value):
        try:
            return FarmerService._normalize_zambian_phone(value, required=False)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_nominee_mobile_money_number(self, value):
        try:
            return FarmerService._normalize_zambian_phone(value, required=False)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_date_of_birth(self, value):
        try:
            return FarmerService._validate_birth_date(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_total_land_hectares(self, value):
        if value < 0:
            raise serializers.ValidationError("Total land cannot be negative.")
        return value

    def validate_cultivated_hectares(self, value):
        if value < 0:
            raise serializers.ValidationError("Cultivated land cannot be negative.")
        return value

    def validate_total_land_ha(self, value):
        if value < 0:
            raise serializers.ValidationError("Total land cannot be negative.")
        return value

    def validate_cultivated_ha(self, value):
        if value < 0:
            raise serializers.ValidationError("Cultivated land cannot be negative.")
        return value

    def validate_zambia_context(self, attrs):
        gps_lat = attrs.get("gps_lat")
        gps_lng = attrs.get("gps_lng")
        if (gps_lat is None) != (gps_lng is None):
            raise serializers.ValidationError(
                {"gps_lat": "Both GPS latitude and longitude are required when capturing GPS."}
            )
        if gps_lat is not None and not (-90 <= float(gps_lat) <= 90):
            raise serializers.ValidationError(
                {"gps_lat": "Latitude must be between -90 and 90."}
            )
        if gps_lng is not None and not (-180 <= float(gps_lng) <= 180):
            raise serializers.ValidationError(
                {"gps_lng": "Longitude must be between -180 and 180."}
            )
        if gps_lat is not None and not (
            FarmerService.ZAMBIA_LATITUDE_RANGE[0]
            <= float(gps_lat)
            <= FarmerService.ZAMBIA_LATITUDE_RANGE[1]
        ):
            raise serializers.ValidationError({"gps_lat": "Latitude must be within Zambia."})
        if gps_lng is not None and not (
            FarmerService.ZAMBIA_LONGITUDE_RANGE[0]
            <= float(gps_lng)
            <= FarmerService.ZAMBIA_LONGITUDE_RANGE[1]
        ):
            raise serializers.ValidationError({"gps_lng": "Longitude must be within Zambia."})

        total_land = attrs.get(
            "total_land_hectares",
            getattr(self.instance, "total_land_hectares", None),
        )
        cultivated_land = attrs.get(
            "cultivated_hectares",
            getattr(self.instance, "cultivated_hectares", None),
        )
        if total_land is not None and cultivated_land is not None and cultivated_land > total_land:
            raise serializers.ValidationError(
                {"cultivated_hectares": "Cultivated land cannot be greater than total land."}
            )

        total_land_ha = attrs.get(
            "total_land_ha",
            getattr(self.instance, "total_land_ha", None),
        )
        cultivated_ha = attrs.get(
            "cultivated_ha",
            getattr(self.instance, "cultivated_ha", None),
        )
        if total_land_ha is not None and cultivated_ha is not None and cultivated_ha > total_land_ha:
            raise serializers.ValidationError(
                {"cultivated_ha": "Cultivated land cannot be greater than total land."}
            )

        return attrs


# Core farmer profile fields.
BASE_FIELDS = [
    "id",
    "first_name",
    "last_name",
    "gender",
    "date_of_birth",
    "nrc_number",
    "phone_number",
    "province",
    "district",
    "camp_extension",
    "village",
    "farming_type",
    "total_land_hectares",
    "cultivated_hectares",
    "primary_crop",
    "secondary_crops",
    "crop_type_id",
    "latitude",
    "longitude",
    "is_verified",
    "verified_by_id",
    "nominee_name",
    "nominee_nrc",
    "mobile_money_number",
    "bank_name",
    "bank_account_number",
    "farmer_details_source",
    "created_at",
    "profile_photo_url",
]

# Staff-facing + farmer-facing serializer: includes all fields.
FULL_FIELDS = BASE_FIELDS + [
    "cooperative_id",
    "ziamis_phone_verified",
    "ziamis_verified_at",
]


class FarmerProfileFullSerializer(FarmerRegistrationValidationMixin, serializers.ModelSerializer):
    """Full serializer for field staff and farmer self-access.

    Includes the nested read-only cooperative name.
    """

    profile_photo_url = serializers.SerializerMethodField(read_only=True)

    cooperative_name = serializers.CharField(
        source="cooperative.name",
        read_only=True,
        allow_null=True,
    )
    province_id = serializers.UUIDField(
        required=False, allow_null=True, write_only=True
    )
    district_id = serializers.UUIDField(
        required=False, allow_null=True, write_only=True
    )
    camp_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    gps_lat = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, write_only=True
    )
    gps_lng = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, write_only=True
    )

    class Meta:
        model = Farmer
        fields = FULL_FIELDS + [
            "cooperative_name",
            "province_id",
            "district_id",
            "camp_id",
            "gps_lat",
            "gps_lng",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "is_verified",
            "verified_by_id",
            "cooperative_name",
            "profile_photo_url",
        ]

    def validate(self, attrs):
        camp_id = attrs.get("camp_id")
        district_id = attrs.get("district_id")
        province_id = attrs.get("province_id")

        if camp_id:
            camp = (
                Camp.objects.select_related("district", "district__province")
                .filter(pk=camp_id)
                .first()
            )
            if camp is None:
                raise serializers.ValidationError(
                    {"camp_id": "Selected camp does not exist."}
                )
            if district_id and str(camp.district_id) != str(district_id):
                raise serializers.ValidationError(
                    {
                        "camp_id": "Selected camp does not belong to the selected district."
                    }
                )
            if province_id and str(camp.district.province_id) != str(province_id):
                raise serializers.ValidationError(
                    {
                        "camp_id": "Selected camp does not belong to the selected province."
                    }
                )

        return super().validate(self.validate_zambia_context(attrs))

    def get_profile_photo_url(self, obj):
        return (getattr(obj, "photo_url", None) or "").strip()


class FarmerListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list endpoints."""

    farmer_id = serializers.CharField(source="farmer_id_display", read_only=True)
    province = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    camp_extension = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField(read_only=True)
    registered_by_name = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Farmer
        fields = [
            "id",
            "farmer_id",
            "first_name",
            "last_name",
            "nrc_number",
            "province",
            "district",
            "camp_extension",
            "camp",
            "primary_crop",
            "is_verified",
            "verification_status",
            "total_land_hectares",
            "latitude",
            "longitude",
            "phone_number",
            "created_at",
            "profile_photo_url",
            "registered_by_name",
        ]

    def get_province(self, obj):
        return obj.province_name

    def get_district(self, obj):
        return obj.district_name

    def get_camp_extension(self, obj):
        return obj.camp_name

    def get_profile_photo_url(self, obj):
        return (getattr(obj, "photo_url", None) or "").strip()

    def get_registered_by_name(self, obj):
        return getattr(obj.registered_by, "full_name", None)


class FarmerDetailSerializer(FarmerRegistrationValidationMixin, serializers.ModelSerializer):
    """Full serializer for detail / create / update."""

    farmer_id = serializers.CharField(source="farmer_id_display", read_only=True)
    district = serializers.CharField(
        source="district_text", required=False, allow_blank=True
    )
    province_id = serializers.UUIDField(
        required=False, allow_null=True, write_only=True
    )
    district_id = serializers.UUIDField(
        required=False, allow_null=True, write_only=True
    )
    camp_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    gps_lat = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, write_only=True
    )
    gps_lng = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, write_only=True
    )
    gps_location = serializers.SerializerMethodField(read_only=True)
    biometric_verification = serializers.DictField(
        required=False,
        allow_empty=True,
        write_only=True,
    )

    # Read-only convenience fields
    province_name = serializers.SerializerMethodField(read_only=True)
    district_name_display = serializers.SerializerMethodField(read_only=True)
    camp_name = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Farmer
        fields = "__all__"
        read_only_fields = [
            "id",
            "farmer_id_display",
            "created_at",
            "updated_at",
            "verified_by",
            "verified_at",
            "photo_url",
            "photo_r2_key",
            "is_deleted",
            "deleted_at",
            "deleted_by",
            "registered_by",
        ]

    def get_province_name(self, obj):
        return obj.province_name

    def get_district_name_display(self, obj):
        return obj.district_name

    def get_camp_name(self, obj):
        return obj.camp_name

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["profile_photo_url"] = (getattr(instance, "photo_url", None) or "").strip()
        return data

    def validate_biometric_verification(self, value):
        if not value:
            return {}

        embedding = value.get("face_template") or []
        if not isinstance(embedding, list):
            raise serializers.ValidationError({"face_template": "Face template must be a list of numbers."})
        if len(embedding) != 512:
            raise serializers.ValidationError({"face_template": "Face template must be 512 dimensions."})

        normalized = []
        for item in embedding:
            try:
                normalized.append(float(item))
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError({"face_template": "Face template values must be numbers."}) from exc

        return {
            "status": "SELF_ENROLLED_PENDING_HANDSHAKE",
            "template_source": str(value.get("template_source") or "mobile_face")[:80],
            "capture_method": str(value.get("capture_method") or "live_camera")[:80],
            "liveness_check": str(value.get("liveness_check") or "camera_stream_capture")[:80],
            "face_template": normalized,
            "face_template_dimensions": len(normalized),
        }

    def validate(self, attrs):
        camp_id = attrs.get("camp_id")
        district_id = attrs.get("district_id")
        province_id = attrs.get("province_id")

        if camp_id:
            camp = (
                Camp.objects.select_related("district", "district__province")
                .filter(pk=camp_id)
                .first()
            )
            if camp is None:
                raise serializers.ValidationError(
                    {"camp_id": "Selected camp does not exist."}
                )
            if district_id and str(camp.district_id) != str(district_id):
                raise serializers.ValidationError(
                    {
                        "camp_id": "Selected camp does not belong to the selected district."
                    }
                )
            if province_id and str(camp.district.province_id) != str(province_id):
                raise serializers.ValidationError(
                    {
                        "camp_id": "Selected camp does not belong to the selected province."
                    }
                )

        return super().validate(self.validate_zambia_context(attrs))

    def update(self, instance, validated_data):
        camp_id = validated_data.pop("camp_id", serializers.empty)
        validated_data.pop("district_id", None)
        validated_data.pop("province_id", None)
        gps_lat = validated_data.pop("gps_lat", None)
        gps_lng = validated_data.pop("gps_lng", None)
        if camp_id is not serializers.empty:
            instance.camp_id = camp_id
        if gps_lat is not None and gps_lng is not None:
            latitude = float(gps_lat)
            longitude = float(gps_lng)
            validated_data["latitude"] = latitude
            validated_data["longitude"] = longitude
            validated_data["gps_location"] = FarmerService.build_gps_location(
                longitude, latitude
            )
        return super().update(instance, validated_data)

    @extend_schema_field(
        {
            "type": "object",
            "properties": {
                "lat": {"type": "number", "format": "double"},
                "lng": {"type": "number", "format": "double"},
            },
            "nullable": True,
        }
    )
    def get_gps_location(self, obj):
        gps_location = obj.gps_location
        if not gps_location:
            if obj.latitude is not None and obj.longitude is not None:
                return {"lat": float(obj.latitude), "lng": float(obj.longitude)}
            return None
        if hasattr(gps_location, "y") and hasattr(gps_location, "x"):
            return {"lat": gps_location.y, "lng": gps_location.x}
        if isinstance(gps_location, dict):
            coordinates = gps_location.get("coordinates")
            if isinstance(coordinates, (list, tuple)) and len(coordinates) >= 2:
                return {"lat": coordinates[1], "lng": coordinates[0]}
        return None


class PresignedUploadURLSerializer(serializers.Serializer):
    upload_url = serializers.URLField()
    key = serializers.CharField()
    expires_in = serializers.IntegerField()


class FarmerPhotoConfirmSerializer(serializers.ModelSerializer):
    class Meta:
        model = Farmer
        fields = ["id", "photo_url", "photo_r2_key"]


class FarmerNomineeSerializer(serializers.ModelSerializer):
    farmer_name = serializers.CharField(source="farmer.full_name", read_only=True)
    farmer_nrc = serializers.CharField(source="farmer.nrc_number", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True, allow_null=True)
    user_full_name = serializers.CharField(source="user.full_name", read_only=True, allow_null=True)
    registered_by_name = serializers.SerializerMethodField()
    farmer_authorized_by_name = serializers.CharField(source="farmer_authorized_by.full_name", read_only=True, allow_null=True)
    nominee_terms_accepted_by_name = serializers.CharField(source="nominee_terms_accepted_by.full_name", read_only=True, allow_null=True)
    permission_summary = serializers.SerializerMethodField()
    consent_status = serializers.SerializerMethodField()
    temporary_password = serializers.SerializerMethodField()

    class Meta:
        model = FarmerNominee
        fields = [
            "id", "farmer", "farmer_name", "farmer_nrc", "user",
            "user_email", "user_full_name",
            "full_name", "nrc_number", "phone_number", "relationship", "notes",
            "face_template", "can_deliver_crop", "can_receive_payment",
            "status", "registered_by", "registered_by_name",
            "farmer_authorized_at", "farmer_authorized_by", "farmer_authorized_by_name",
            "nominee_terms_accepted_at", "nominee_terms_accepted_by", "nominee_terms_accepted_by_name",
            "terms_version", "terms_acceptance_method", "identity_verified_at",
            "permission_summary", "consent_status", "temporary_password",
            "season_code",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "farmer_name", "farmer_nrc", "user", "user_email", "user_full_name",
            "status", "registered_by", "registered_by_name",
            "farmer_authorized_at", "farmer_authorized_by", "farmer_authorized_by_name",
            "nominee_terms_accepted_at", "nominee_terms_accepted_by", "nominee_terms_accepted_by_name",
            "terms_version", "terms_acceptance_method", "identity_verified_at",
            "permission_summary", "consent_status", "temporary_password",
            "created_at", "updated_at",
        ]

    def get_registered_by_name(self, obj):
        return getattr(obj.registered_by, "full_name", None)

    def get_permission_summary(self, obj):
        return obj.permission_summary

    def get_consent_status(self, obj):
        if obj.status == FarmerNominee.Status.REVOKED:
            return "revoked"
        if obj.has_farmer_authorization and obj.has_nominee_terms_acceptance:
            return "ready"
        if not obj.has_farmer_authorization:
            return "pending_farmer_authorization"
        return "pending_nominee_terms"

    def get_temporary_password(self, obj):
        return getattr(obj, "_temporary_password", "")

    def validate(self, data):
        farmer = data.get("farmer") or getattr(self.instance, "farmer", None)
        if not farmer:
            return data

        season_code = data.get("season_code", getattr(self.instance, "season_code", ""))
        can_deliver = data.get(
            "can_deliver_crop",
            getattr(self.instance, "can_deliver_crop", False),
        )
        can_receive = data.get(
            "can_receive_payment",
            getattr(self.instance, "can_receive_payment", False),
        )

        if not can_deliver and not can_receive:
            raise serializers.ValidationError(
                "At least one permission (hand over produce or receive payment) must be granted."
            )

        # Check the 2 non-revoked nominee slot limit.
        if self.instance is None or farmer != self.instance.farmer or season_code != self.instance.season_code:
            count = FarmerNominee.count_non_revoked(
                farmer,
                season_code,
                exclude_id=getattr(self.instance, "id", None),
            )
            if count >= 2:
                raise serializers.ValidationError(
                    "A farmer can have a maximum of 2 non-revoked nominees per season."
                )

        return data


class FarmerNomineeStatusSerializer(serializers.ModelSerializer):
    """For status transitions: activate / revoke."""

    class Meta:
        model = FarmerNominee
        fields = ["id", "status", "farmer"]
        read_only_fields = ["id", "farmer"]

    def validate_status(self, value):
        if value not in {FarmerNominee.Status.ACTIVE, FarmerNominee.Status.REVOKED}:
            raise serializers.ValidationError("Status can only be changed to ACTIVE or REVOKED.")
        return value
