import re

from rest_framework import serializers

from .models import FarmerConsentKey, FarmerCreditScore


class FarmerCreditScoreSerializer(serializers.ModelSerializer):
    farmer_name = serializers.CharField(source="farmer.full_name", read_only=True)
    farmer_nrc = serializers.CharField(source="farmer.nrc_number", read_only=True)
    district = serializers.CharField(source="farmer.district", read_only=True)

    class Meta:
        model = FarmerCreditScore
        fields = [
            "id",
            "farmer",
            "farmer_name",
            "farmer_nrc",
            "district",
            "season",
            "score",
            "band",
            "signals",
            "computed_at",
        ]
        read_only_fields = fields


class FarmerConsentKeySerializer(serializers.ModelSerializer):
    public_url = serializers.SerializerMethodField()

    class Meta:
        model = FarmerConsentKey
        fields = [
            "id",
            "farmer",
            "season",
            "consent_key",
            "purpose",
            "expires_at",
            "last_accessed_at",
            "is_active",
            "created_at",
            "public_url",
        ]
        read_only_fields = fields

    def get_public_url(self, obj):
        request = self.context.get("request")
        path = f"/api/v1/analytics/public/score/{obj.consent_key}/"
        return request.build_absolute_uri(path) if request else path


class FarmerScoreComputeSerializer(serializers.Serializer):
    farmer_id = serializers.UUIDField(required=False)
    season = serializers.CharField(required=False, allow_blank=False, max_length=20)


class FarmerConsentKeyCreateSerializer(serializers.Serializer):
    farmer_id = serializers.UUIDField(required=False)
    season = serializers.CharField(required=False, allow_blank=False, max_length=20)
    expires_in_days = serializers.IntegerField(required=False, min_value=1, max_value=180, default=30)
    purpose = serializers.CharField(required=False, allow_blank=True, max_length=120)


class FarmerCreditScorePublicSerializer(serializers.ModelSerializer):
    farmer_name = serializers.CharField(source="farmer.full_name", read_only=True)
    district = serializers.CharField(source="farmer.district", read_only=True)

    class Meta:
        model = FarmerCreditScore
        fields = [
            "farmer_name",
            "district",
            "season",
            "score",
            "band",
            "signals",
            "computed_at",
        ]


class YieldPredictionRequestSerializer(serializers.Serializer):
    farmer_id = serializers.UUIDField()
    season = serializers.CharField(required=True, allow_blank=False, max_length=20)

    def validate_season(self, value: str) -> str:
        season = str(value or "").strip()
        if not re.match(r"^\d{4}/(\d{2}|\d{4})$", season):
            raise serializers.ValidationError("Season must be in YYYY/YY or YYYY/YYYY format.")
        return season
