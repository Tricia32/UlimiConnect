from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "market_prices"
router = DefaultRouter()
router.register("market", views.MarketPriceViewSet, basename="market-price")

urlpatterns = [path("", include(router.urls))]
