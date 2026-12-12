"""Operations workspace routes, mounted at /api/v1/operations/."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import ops_views as views

app_name = "operations"
router = DefaultRouter()
router.register("transporters", views.TransporterViewSet, basename="transporter")
router.register("drivers", views.DriverViewSet, basename="driver")
router.register("farmers", views.FarmerRecordViewSet, basename="farmer-record")
router.register("buyers", views.BuyerRecordViewSet, basename="buyer-record")
router.register("deliveries", views.OpsDeliveryViewSet, basename="delivery")

urlpatterns = [
    path("me/", views.OperationsMeView.as_view(), name="me"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("officers/", views.OfficerAccessView.as_view(), name="officers"),
    path("documents/<uuid:pk>/download/", views.OpsDocumentDownloadView.as_view(), name="document-download"),
    path("", include(router.urls)),
]
