from django.contrib import admin

from .models import BlockchainBlock


@admin.register(BlockchainBlock)
class BlockchainBlockAdmin(admin.ModelAdmin):
    list_display = ("index", "payment_id", "block_hash", "prev_hash", "timestamp")
    list_filter = ("timestamp",)
    search_fields = ("payment_id", "block_hash", "prev_hash", "polygon_tx_hash")
    readonly_fields = ("timestamp",)
