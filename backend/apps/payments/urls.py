from django.urls import include, path
from rest_framework.routers import DefaultRouter
from . import views

app_name = "payments"
router = DefaultRouter()
router.register("payments", views.PaymentViewSet, basename="payment")

urlpatterns = [
    path("payments/webhook/", views.PaymentWebhookView.as_view(), name="payment-webhook"),
    path("", include(router.urls)),
]
