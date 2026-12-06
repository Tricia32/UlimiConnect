"""Blockchain models for the ChainLedger payment audit trail."""
import uuid

from django.db import models


class BlockchainBlock(models.Model):
    """Tamper-evident hash-chain block for a completed payment."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    index = models.PositiveIntegerField(unique=True, db_index=True)
    payment_id = models.UUIDField(db_index=True)
    payload_hash = models.CharField(max_length=64)
    prev_hash = models.CharField(max_length=64)
    block_hash = models.CharField(max_length=64)
    timestamp = models.DateTimeField(auto_now_add=True)
    polygon_tx_hash = models.CharField(max_length=66, null=True, blank=True)
    merkle_root = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        db_table = "blockchain_block"
        ordering = ["index"]

    def __str__(self):
        return f"Block #{self.index} — payment {self.payment_id}"
