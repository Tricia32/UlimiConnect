from __future__ import annotations

from io import BytesIO

from django.core import signing
from django.http import FileResponse
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .storage import r2_storage
from apps.farmers.models import Farmer


class FarmerPhotoPresignedUploadSerializer(serializers.Serializer):
    farmer_id = serializers.CharField(max_length=64)
    content_type = serializers.CharField(default="image/jpeg")
    expires_in = serializers.IntegerField(default=300, min_value=60, max_value=900)


class FarmerPhotoPresignedUploadView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=FarmerPhotoPresignedUploadSerializer,
        responses={
            200: inline_serializer(
                name="FarmerPhotoPresignedUploadResponse",
                fields={
                    "url": serializers.URLField(),
                    "key": serializers.CharField(),
                    "expires_in": serializers.IntegerField(),
                },
            )
        },
    )
    def post(self, request):
        serializer = FarmerPhotoPresignedUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        farmer_id = serializer.validated_data["farmer_id"]
        if getattr(request.user, "role", None) == "farmer":
            owns_farmer = Farmer.objects.filter(id=farmer_id, user=request.user).exists()
            if not owns_farmer:
                return Response(
                    {"detail": "Farmers can only request upload URLs for their own profile photo."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        content_type = serializer.validated_data["content_type"]
        expires_in = serializer.validated_data["expires_in"]

        key = r2_storage.farmer_photo_key(farmer_id)
        token = signing.dumps({"key": key, "content_type": content_type}, salt="direct-media-upload")
        payload = r2_storage.generate_presigned_upload_url(
            key=key,
            content_type=content_type,
            expires_in=expires_in,
            request=request,
            token=token,
        )
        return Response(payload, status=status.HTTP_200_OK)


class DirectMediaUploadView(APIView):
    permission_classes = [AllowAny]
    http_method_names = ["put", "options"]

    def put(self, request):
        token = request.query_params.get("token", "")
        if not token:
            return Response({"detail": "Missing upload token."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = signing.loads(token, salt="direct-media-upload", max_age=900)
        except signing.BadSignature:
            return Response({"detail": "Invalid or expired upload token."}, status=status.HTTP_403_FORBIDDEN)

        key = payload.get("key", "")
        content_type = request.headers.get("Content-Type") or payload.get("content_type") or "application/octet-stream"

        try:
            r2_storage.upload_file(BytesIO(request.body), key=key, content_type=content_type)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return HttpResponse(status=status.HTTP_200_OK)


class LocalMediaServeView(APIView):
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    def get(self, request, key: str):
        try:
            r2_storage._validate_key(key)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        local_path = r2_storage._local_media_path(key)
        if not local_path.exists() or not local_path.is_file():
            return Response({"detail": "File not found."}, status=status.HTTP_404_NOT_FOUND)

        content_type = "image/jpeg"
        if key.endswith(".png"):
            content_type = "image/png"
        elif key.endswith(".webp"):
            content_type = "image/webp"

        return FileResponse(local_path.open("rb"), content_type=content_type)
