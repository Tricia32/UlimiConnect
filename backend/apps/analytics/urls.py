from django.urls import include, path
from rest_framework.routers import DefaultRouter
from . import views

app_name = "analytics"
router = DefaultRouter()
router.register("credit-scores", views.CreditScoreViewSet, basename="credit-score")

urlpatterns = [
    path("farmer-density/", views.FarmerDensityView.as_view(), name="farmer-density"),
    path("farmer-verification-summary/", views.FarmerVerificationSummaryView.as_view(), name="farmer-verification-summary"),
    path(
        "farmers/<uuid:farmer_id>/activity-timeline/",
        views.FarmerActivityTimelineView.as_view(),
        name="farmer-activity-timeline",
    ),
    path(
        "yield-prediction/<uuid:pk>/confidence/",
        views.YieldPredictionConfidenceView.as_view(),
        name="yield-prediction-confidence",
    ),
    path("yield-prediction/", views.YieldPredictionView.as_view(), name="yield-prediction"),
    path("public/score/<str:consent_key>/", views.PublicCreditScoreView.as_view(), name="public-credit-score"),
    path("", include(router.urls)),
]
