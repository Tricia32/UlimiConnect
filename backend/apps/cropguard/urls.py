from django.urls import include, path
from rest_framework.routers import DefaultRouter
from . import views

app_name = "cropguard"
router = DefaultRouter()
router.register("detections", views.CropGuardViewSet, basename="detection")

urlpatterns = [path("", include(router.urls))]
