from rest_framework import serializers
from .models import Delivery, DeliveryDocument


class DocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryDocument
        fields = ['id', 'kind', 'reference', 'created_at', 'uploaded_by']
        read_only_fields = fields


class DeliverySerializer(serializers.ModelSerializer):
    transport_cost_zmw = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cost_payer = serializers.CharField(read_only=True)
    documents = DocumentSerializer(many=True, read_only=True)
    driver_name = serializers.CharField(source='driver.full_name', read_only=True, default='')

    class Meta:
        model = Delivery
        fields = ['transport_cost_zmw', 'cost_payer', 'id', 'produce', 'quantity', 'unit', 'pickup', 'destination', 'pickup_lat', 'pickup_lng', 'destination_lat', 'destination_lng', 'preferred_date', 'buyer_name', 'buyer_phone', 'cold_chain_required', 'min_temperature', 'max_temperature', 'status', 'driver_name', 'documents', 'created_at']
        read_only_fields = ['id', 'status', 'driver_name', 'documents', 'created_at']

    def validate(self, attrs):
        for point in ('pickup', 'destination'):
            if (attrs.get(f'{point}_lat') is None) != (attrs.get(f'{point}_lng') is None):
                raise serializers.ValidationError({point: 'A map pin needs both latitude and longitude.'})
        low, high = attrs.get('min_temperature'), attrs.get('max_temperature')
        if (low is None) != (high is None):
            raise serializers.ValidationError('Enter both minimum and maximum temperatures, or leave both blank.')
        if low is not None and low > high:
            raise serializers.ValidationError('Minimum temperature cannot exceed maximum temperature.')
        if (low is not None or high is not None) and not attrs.get('cold_chain_required', False):
            raise serializers.ValidationError('Select cold chain when entering a temperature range.')
        return attrs


class DriverFixSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-85, max_value=85)
    lng = serializers.FloatField(min_value=-180, max_value=180)
    accuracy = serializers.FloatField(min_value=0, max_value=500)
    captured_at = serializers.DateTimeField()

    def validate_captured_at(self, value):
        from django.utils import timezone

        if not -10 <= (timezone.now() - value).total_seconds() <= 45:
            raise serializers.ValidationError('A recent GPS fix is required.')
        return value
