from django.urls import path
from . import views

app_name = "agrobot"

urlpatterns = [
    path("whatsapp/webhook/", views.WhatsAppWebhookView.as_view(), name="whatsapp-webhook"),
    path("ussd/callback/", views.USSDCallbackView.as_view(), name="ussd-callback"),
]
