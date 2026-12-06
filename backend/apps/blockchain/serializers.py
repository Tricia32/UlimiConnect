from rest_framework import serializers

from .models import BlockchainBlock


class BlockchainBlockSerializer(serializers.ModelSerializer):
    class Meta:
        model = BlockchainBlock
        fields = [
            "id",
            "index",
            "payment_id",
            "payload_hash",
            "prev_hash",
            "block_hash",
            "timestamp",
            "polygon_tx_hash",
            "merkle_root",
        ]
        read_only_fields = fields


class BlockchainAddBlockSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
