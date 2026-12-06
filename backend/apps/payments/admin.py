from django.contrib import admin

from .models import PaymentRecord


@admin.register(PaymentRecord)
class PaymentRecordAdmin(admin.ModelAdmin):
    list_display = ("provider_reference", "farmer", "amount", "provider", "status", "quarter", "created_at")
    list_filter = ("provider", "status", "quarter", "currency")
    search_fields = ("provider_reference", "idempotency_key", "farmer__nrc_number", "farmer__phone_number")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("farmer", "initiated_by")
