"""Serializers for facial biometric enrollment, verification, and handshake."""

from rest_framework import serializers


class BiometricEnrollmentSerializer(serializers.Serializer):
    """Accept a 512-dim facial embedding from a mobile client."""

    embedding = serializers.ListField(
        child=serializers.FloatField(),
        min_length=512,
        max_length=512,
        help_text="512-dim float vector from MobileFaceNet inference.",
    )

    def validate_embedding(self, value):
        if len(value) != 512:
            raise serializers.ValidationError("Embedding must be exactly 512 dimensions.")
        for val in value:
            if val < -1.0 or val > 1.0:
                raise serializers.ValidationError(
                    "Embedding values must be in range [-1.0, 1.0]."
                )
        return value


class BiometricVerificationSerializer(serializers.Serializer):
    """Verify a probe embedding against a farmer record by NRC."""

    nrc_number = serializers.CharField(
        max_length=20,
        help_text="NRC number of the farmer to verify against.",
    )
    embedding = serializers.ListField(
        child=serializers.FloatField(),
        min_length=512,
        max_length=512,
        help_text="512-dim float vector from MobileFaceNet inference.",
    )

    def validate_embedding(self, value):
        if len(value) != 512:
            raise serializers.ValidationError("Embedding must be exactly 512 dimensions.")
        for val in value:
            if val < -1.0 or val > 1.0:
                raise serializers.ValidationError(
                    "Embedding values must be in range [-1.0, 1.0]."
                )
        return value


class BiometricHandshakeSerializer(serializers.Serializer):
    """Confirm a self-enrolled farmer's identity (Trust Handshake)."""

    farmer_id = serializers.UUIDField(help_text="UUID of the farmer to confirm.")
