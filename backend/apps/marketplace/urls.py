from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "marketplace"
router = DefaultRouter()
router.register("listings", views.ListingViewSet, basename="listing")
router.register("inquiries", views.InquiryViewSet, basename="inquiry")
router.register("ratings", views.RatingViewSet, basename="rating")
router.register("reports", views.ListingReportViewSet, basename="listing-report")

urlpatterns = [
    path("loads/", views.LoadView.as_view(), name="loads"),
    path("buyers/signup/", views.BuyerSignupView.as_view(), name="buyer-signup"),
    path("buyers/me/", views.BuyerProfileView.as_view(), name="buyer-me"),
    path("", include(router.urls)),
]
