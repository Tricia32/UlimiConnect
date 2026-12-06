from django.urls import path

from .storage_views import DirectMediaUploadView, FarmerPhotoPresignedUploadView, LocalMediaServeView

app_name = "storage"

urlpatterns = [
    path(
        "local-media/<path:key>",
        LocalMediaServeView.as_view(),
        name="local-media",
    ),
    path(
        "direct-upload/",
        DirectMediaUploadView.as_view(),
        name="direct-upload",
    ),
    path(
        "presigned/farmer-photo/",
        FarmerPhotoPresignedUploadView.as_view(),
        name="presigned-farmer-photo",
    ),
]
