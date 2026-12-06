from django.contrib import admin

from .models import Cooperative, CropType, District, Farmer


@admin.register(CropType)
class CropTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(District)
class DistrictAdmin(admin.ModelAdmin):
    list_display = ("name", "province", "code", "created_at")
    list_filter = ("province",)
    search_fields = ("name", "province", "code")


@admin.register(Cooperative)
class CooperativeAdmin(admin.ModelAdmin):
    list_display = ("name", "registration_number", "district", "created_at")
    list_filter = ("district__province",)
    search_fields = ("name", "registration_number", "district__name")


@admin.register(Farmer)
class FarmerAdmin(admin.ModelAdmin):
    list_display = (
        "first_name",
        "last_name",
        "nrc_number",
        "phone_number",
        "district_name",
        "camp_name",
        "is_verified",
        "is_deleted",
        "created_at",
    )
    list_filter = ("is_verified", "is_deleted", "province", "district_text", "farming_type", "gender")
    search_fields = ("first_name", "last_name", "nrc_number", "phone_number", "district_text", "camp_extension")
    readonly_fields = ("created_at", "updated_at", "verified_at", "deleted_at")
    autocomplete_fields = (
        "user",
        "registered_by",
        "district_ref",
        "crop_type",
        "cooperative",
        "verified_by",
        "deleted_by",
    )
