from django.contrib import admin

from .models import BuyerProfile, ListingInquiry, ListingReport, ProduceListing, Rating


@admin.register(BuyerProfile)
class BuyerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "buyer_type", "organisation_name", "province", "district_text", "created_at")
    list_filter = ("buyer_type", "province")
    search_fields = ("user__full_name", "user__phone_number", "organisation_name")
    raw_id_fields = ("user", "district")


@admin.register(ProduceListing)
class ProduceListingAdmin(admin.ModelAdmin):
    list_display = ("reference_code", "produce_name", "farmer", "quantity", "unit", "price_zmw", "status", "source", "created_at")
    list_filter = ("status", "source", "unit", "province")
    search_fields = ("reference_code", "produce_name", "farmer__first_name", "farmer__last_name", "farmer__phone_number")
    raw_id_fields = ("farmer", "crop_type", "district", "created_by", "removed_by")
    readonly_fields = ("reference_code", "created_at", "updated_at")


@admin.register(ListingInquiry)
class ListingInquiryAdmin(admin.ModelAdmin):
    list_display = ("listing", "buyer", "status", "created_at")
    list_filter = ("status",)
    raw_id_fields = ("listing", "buyer")


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ("ratee", "rater", "score", "is_hidden", "created_at")
    list_filter = ("score", "is_hidden")
    raw_id_fields = ("inquiry", "rater", "ratee", "hidden_by")


@admin.register(ListingReport)
class ListingReportAdmin(admin.ModelAdmin):
    list_display = ("listing", "reporter", "reason", "status", "created_at")
    list_filter = ("reason", "status")
    raw_id_fields = ("listing", "reporter", "resolved_by")
