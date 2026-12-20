from django.contrib import admin

from .models import MarketPrice, PriceAlert


@admin.register(MarketPrice)
class MarketPriceAdmin(admin.ModelAdmin):
    list_display = ("commodity", "source", "price_zmw", "unit", "province", "district", "market_name", "observed_on", "is_active")
    list_filter = ("commodity", "source", "unit", "province", "season", "is_active")
    search_fields = ("commodity", "source", "province", "season")
    readonly_fields = ("recorded_at",)


@admin.register(PriceAlert)
class PriceAlertAdmin(admin.ModelAdmin):
    list_display = ("farmer", "commodity", "alert_type", "threshold_pct", "triggered_at", "message_sent")
    list_filter = ("commodity", "alert_type", "message_sent")
    search_fields = ("farmer__first_name", "farmer__last_name", "farmer__nrc_number")
    readonly_fields = ("triggered_at",)
