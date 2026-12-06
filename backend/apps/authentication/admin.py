from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CustomUser, OTPToken


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "phone_number", "role", "is_staff", "is_active", "date_joined")
    list_filter = ("role", "is_staff", "is_active", "is_superuser")
    search_fields = ("email", "full_name", "phone_number")
    readonly_fields = ("date_joined", "last_login", "last_login_ip", "failed_login_attempts")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("full_name", "phone_number", "role")}),
        ("Access", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Security", {"fields": ("google_sub", "failed_login_attempts", "locked_until", "last_login_ip")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "phone_number", "role", "password1", "password2", "is_staff", "is_superuser"),
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        obj._skip_role_guard = True
        super().save_model(request, obj, form, change)


@admin.register(OTPToken)
class OTPTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "code", "is_used", "expires_at", "created_at")
    list_filter = ("is_used", "created_at", "expires_at")
    search_fields = ("user__email", "user__phone_number", "code")
    readonly_fields = ("created_at",)
