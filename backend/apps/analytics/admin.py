from django.contrib import admin

from .models import FarmerCreditScore


@admin.register(FarmerCreditScore)
class FarmerCreditScoreAdmin(admin.ModelAdmin):
    list_display = ("farmer", "score", "band", "season", "computed_at")
    list_filter = ("band", "season", "computed_at")
    search_fields = ("farmer__nrc_number", "farmer__phone_number", "farmer__first_name", "farmer__last_name")
    readonly_fields = ("computed_at",)
    autocomplete_fields = ("farmer",)