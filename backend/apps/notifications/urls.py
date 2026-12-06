"""Notification API routes."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "notifications"

router = DefaultRouter()
router.register("logs", views.NotificationLogViewSet, basename="notification-log")

urlpatterns = [
	path("send/sms/", views.SendSMSNotificationView.as_view(), name="send-sms"),
	path("send/push/", views.SendPushNotificationView.as_view(), name="send-push"),
	path("send/email/", views.SendEmailNotificationView.as_view(), name="send-email"),
	path("preferences/", views.NotificationPreferencesView.as_view(), name="notification-preferences"),
	path("stream/", views.NotificationEventStreamView.as_view(), name="notification-stream"),
	path("", include(router.urls)),
]
