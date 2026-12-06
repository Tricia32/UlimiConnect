from rest_framework import serializers

from .models import PaymentRecord


class PaymentProviderField(serializers.ChoiceField):
    def to_internal_value(self, data):
        if isinstance(data, str) and data.upper() == "LENCO":
            data = "LIPILA"
        return super().to_internal_value(data)


class PaymentRecordSerializer(serializers.ModelSerializer):
    farmer_name = serializers.SerializerMethodField()
    initiated_by_name = serializers.SerializerMethodField()
    authorised_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PaymentRecord
        fields = "__all__"
        read_only_fields = [
            "id", "idempotency_key", "status", "provider_reference",
            "failure_reason", "quarter", "chain_block_index",
            "bcl_reference", "collected_by_nominee", "nominee_nrc",
            "created_at", "updated_at",
        ]

    def get_farmer_name(self, obj):
        return f"{obj.farmer.first_name} {obj.farmer.last_name}".strip()

    def get_initiated_by_name(self, obj):
        return getattr(obj.initiated_by, "full_name", None)

    def get_authorised_by_name(self, obj):
        metadata = obj.metadata if isinstance(obj.metadata, dict) else {}
        return metadata.get("authorised_by_name")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get("provider") == "LENCO":
            data["provider"] = "LIPILA"
        meta = instance.metadata if isinstance(instance.metadata, dict) else {}
        data["merchant_reference"] = (
            meta.get("merchant_reference")
            or meta.get("lipila_reference")
            or (instance.provider_reference or "")
        )
        return data


class PaymentInitiateSerializer(serializers.Serializer):
    listing_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Optional produce listing this payment settles.",
    )
    farmer_id = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    provider = PaymentProviderField(choices=PaymentRecord.Provider.choices)
    payment_method = serializers.ChoiceField(
        choices=[
            ("mobile_money", "mobile_money"),
            ("card", "card"),
            ("bank", "bank"),
        ],
        required=False,
        default="mobile_money",
    )
    is_emergency = serializers.BooleanField(required=False, default=False)
    is_tax_exempt = serializers.BooleanField(required=False, default=False)
    tax_exemption_reference = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False)
    bank_account = serializers.CharField(max_length=30, required=False)
    nominee_id = serializers.UUIDField(required=False, allow_null=True)
    # Lipila card collections still benefit from a payer email; use farmer account email or this override.
    payer_email = serializers.EmailField(required=False, allow_blank=True)
