from django.contrib import admin

from .models import CropGuardAdvisory, CropGuardDetection


@admin.register(CropGuardDetection)
class CropGuardDetectionAdmin(admin.ModelAdmin):
    list_display = ("disease_label", "severity", "farmer", "camp", "submitted_by", "is_verified", "advisory_sent", "created_at")
    list_filter = ("severity", "is_verified", "advisory_sent", "submitted_by_role", "camp")
    search_fields = ("disease_label", "farmer__nrc_number", "farmer__phone_number", "camp")
    readonly_fields = ("created_at", "verified_at", "advisory_sent_at")
    autocomplete_fields = ("farmer", "submitted_by", "verified_by")


@admin.register(CropGuardAdvisory)
class CropGuardAdvisoryAdmin(admin.ModelAdmin):
    list_display = ("disease_label", "severity", "created_at", "updated_at")
    list_filter = ("severity",)
    search_fields = ("disease_label",)
    readonly_fields = ("created_at", "updated_at")
