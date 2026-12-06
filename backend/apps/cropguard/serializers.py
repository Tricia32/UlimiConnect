"""CropGuard serializers."""
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from .models import CropGuardAdvisory, CropGuardDetection


class CropGuardDetectionListSerializer(serializers.ModelSerializer):
    farmer_name = serializers.SerializerMethodField()
    farmer_nrc = serializers.CharField(source="farmer.nrc_number", read_only=True)

    class Meta:
        model = CropGuardDetection
        fields = [
            "id",
            "farmer_name",
            "farmer_nrc",
            "camp",
            "disease_label",
            "severity",
            "confidence",
            "submitted_by_role",
            "is_verified",
            "created_at",
            "thumbnail_url",
        ]

    @extend_schema_field(serializers.CharField())
    def get_farmer_name(self, obj):
        return f"{obj.farmer.first_name} {obj.farmer.last_name}".strip()


class CropGuardDetectionDetailSerializer(serializers.ModelSerializer):
    treatment_steps = serializers.SerializerMethodField()
    gps_location = serializers.SerializerMethodField()
    verified_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CropGuardDetection
        fields = "__all__"

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_treatment_steps(self, obj):
        advisory = CropGuardAdvisory.objects.filter(
            disease_label__iexact=obj.disease_label,
            severity=obj.severity,
        ).first()
        return advisory.treatment_steps if advisory else []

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
        if not obj.gps_location:
            return None
        return {"lat": obj.gps_location.y, "lng": obj.gps_location.x}

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_verified_by_name(self, obj):
        return obj.verified_by.full_name if obj.verified_by else None


class FarmerDetectionSerializer(serializers.ModelSerializer):
    treatment_steps = serializers.SerializerMethodField()

    class Meta:
        model = CropGuardDetection
        fields = [
            "id",
            "disease_label",
            "severity",
            "confidence",
            "advisory_text",
            "treatment_steps",
            "image_url",
            "thumbnail_url",
            "alert_staff",
            "alert_staff_at",
            "created_at",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_treatment_steps(self, obj):
        advisory = CropGuardAdvisory.objects.filter(
            disease_label__iexact=obj.disease_label,
            severity=obj.severity,
        ).first()
        return advisory.treatment_steps if advisory else []


class DetectionCreateSerializer(serializers.Serializer):
    farmer_id = serializers.UUIDField()
    image_r2_key = serializers.CharField()
    disease_label = serializers.CharField()
    confidence = serializers.DecimalField(max_digits=5, decimal_places=4)
    severity = serializers.ChoiceField(choices=CropGuardDetection.SeverityChoices.choices)
    gps_lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    gps_lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)


class AdvisorySerializer(serializers.Serializer):
    disease_label = serializers.CharField()
    severity = serializers.CharField()
    advisory_text = serializers.CharField()
    treatment_steps = serializers.ListField()
    advisory_text_bem = serializers.CharField(allow_blank=True)
    advisory_text_nya = serializers.CharField(allow_blank=True)
    advisory_text_toi = serializers.CharField(allow_blank=True)


class PresignedUploadURLSerializer(serializers.Serializer):
    upload_url = serializers.URLField()
    key = serializers.CharField()
    expires_in = serializers.IntegerField()
