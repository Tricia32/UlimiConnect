from django.contrib import admin

from .models import NotificationLog


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("channel", "recipient_phone", "recipient_email", "status", "retry_count", "created_at", "sent_at")
    list_filter = ("channel", "status", "created_at")
    search_fields = ("recipient_phone", "recipient_email", "subject", "body")
    readonly_fields = ("created_at", "sent_at")
