from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "farmers"
router = DefaultRouter()
router.register("farmers", views.FarmerViewSet, basename="farmer")
router.register("nominees", views.FarmerNomineeViewSet, basename="nominee")

urlpatterns = [
    path("farmers/bulk-operations/", views.FarmerBulkOperationsView.as_view(), name="farmers-bulk-operations"),
    path("locations/camps/<uuid:pk>/", views.CampDetailView.as_view(), name="location-camp-detail"),
    path("locations/camps/<uuid:pk>/metadata/", views.CampMetadataView.as_view(), name="location-camp-metadata"),
    path("", include(router.urls)),
    path("farmers/district/dashboard/", views.DistrictDashboardView.as_view()),
    path("locations/provinces/", views.ProvinceListView.as_view()),
    path("locations/districts/", views.DistrictListView.as_view()),
    path("locations/camps/", views.CampListView.as_view()),
    # ── Biometric ────────────────────────────────────────────────────
    path("biometric/verify/", views.BiometricVerifyView.as_view(), name="biometric-verify"),
]
