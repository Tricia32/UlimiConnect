from rest_framework import serializers

from .models import MarketPrice


class MarketPriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = MarketPrice
        fields = [
            "id",
            "commodity",
            "source",
            "price_zmw",
            "unit",
            "province", "district", "market_name", "observed_on",
            "season",
            "recorded_at",
            "is_active",
        ]
        read_only_fields = ["id", "recorded_at"]
