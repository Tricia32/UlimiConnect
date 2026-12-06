from __future__ import annotations

import logging
from pathlib import Path
import re
from typing import IO, Any

from django.conf import settings

logger = logging.getLogger(__name__)

try:
    import boto3  # type: ignore
except Exception:
    boto3 = None

try:
    from botocore.exceptions import ClientError  # type: ignore
except Exception:
    class ClientError(Exception):
        pass

try:
    from botocore.config import Config  # type: ignore
except Exception:
    class Config:
        def __init__(self, *args, **kwargs):
            pass

try:
    from decouple import config  # type: ignore
except Exception:
    import os

    def config(key, default="", cast=None):
        value = os.getenv(key, default)
        if cast is None:
            return value
        try:
            return cast(value)
        except Exception:
            return default


class CloudflareR2Storage:
    """
    Singleton wrapper around boto3 S3 client pointed at Cloudflare R2.
    All methods return public CDN URLs, never presigned URLs for public assets,
    but presigned PUT URLs for secure farmer photo uploads.
    """

    FARMER_PHOTO_PATTERN = re.compile(r"^farmers/photos/[A-Za-z0-9_-]+\.jpg$")
    FARMER_NRC_FRONT_PATTERN = re.compile(r"^farmers/nrc/[A-Za-z0-9_-]+_front\.jpg$")
    FARMER_NRC_BACK_PATTERN = re.compile(r"^farmers/nrc/[A-Za-z0-9_-]+_back\.jpg$")
    CROPGUARD_DETECTION_PATTERN = re.compile(r"^cropguard/detections/[A-Za-z0-9_-]+\.jpg$")
    CROPGUARD_THUMBNAIL_PATTERN = re.compile(r"^cropguard/thumbnails/[A-Za-z0-9_-]+_thumb\.jpg$")

    def __init__(self) -> None:
        self.endpoint_url = config("R2_ENDPOINT_URL", default="")
        self.access_key_id = config("R2_ACCESS_KEY_ID", default="")
        self.secret_access_key = config("R2_SECRET_ACCESS_KEY", default="")
        self.bucket = config("R2_BUCKET_NAME", default="")
        self.public_base_url = config("R2_PUBLIC_URL", default="").rstrip("/")
        self.local_media_base_url = config("LOCAL_MEDIA_BASE_URL", default="").rstrip("/")
        self.local_media_root = Path(
            config("LOCAL_MEDIA_ROOT", default=str(Path(settings.BASE_DIR) / ".local_media"))
        )
        self._client = None

    def uses_local_media_fallback(self) -> bool:
        return not (self.endpoint_url and self.access_key_id and self.secret_access_key and self.bucket)

    def _local_media_path(self, key: str) -> Path:
        return self.local_media_root / key

    def _resolved_public_base_url(self, base_url: str | None = None) -> str:
        return (base_url or self.local_media_base_url or "").rstrip("/")

    def _local_media_url(self, key: str, *, base_url: str | None = None) -> str:
        media_path = f"/api/v1/storage/local-media/{key}"
        resolved_base = self._resolved_public_base_url(base_url)
        return f"{resolved_base}{media_path}" if resolved_base else media_path

    def build_local_upload_url(self, key: str, token: str, *, base_url: str | None = None) -> str:
        resolved_base = self._resolved_public_base_url(base_url)
        upload_path = f"/api/v1/storage/direct-upload/?token={token}"
        return f"{resolved_base}{upload_path}" if resolved_base else upload_path

    @property
    def client(self):
        if self._client is None:
            if boto3 is None:
                raise RuntimeError("boto3 is required for R2 storage client")
            self._client = boto3.client(
                service_name="s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                config=Config(signature_version="s3v4"),
                region_name="auto",
            )
        return self._client

    @classmethod
    def farmer_photo_key(cls, farmer_id: str | int) -> str:
        return f"farmers/photos/{farmer_id}.jpg"

    @classmethod
    def farmer_nrc_front_key(cls, farmer_id: str | int) -> str:
        return f"farmers/nrc/{farmer_id}_front.jpg"

    @classmethod
    def farmer_nrc_back_key(cls, farmer_id: str | int) -> str:
        return f"farmers/nrc/{farmer_id}_back.jpg"

    @classmethod
    def cropguard_detection_key(cls, detection_id: str | int) -> str:
        return f"cropguard/detections/{detection_id}.jpg"

    @classmethod
    def cropguard_thumbnail_key(cls, detection_id: str | int) -> str:
        return f"cropguard/thumbnails/{detection_id}_thumb.jpg"

    def _validate_key(self, key: str) -> None:
        patterns = (
            self.FARMER_PHOTO_PATTERN,
            self.FARMER_NRC_FRONT_PATTERN,
            self.FARMER_NRC_BACK_PATTERN,
            self.CROPGUARD_DETECTION_PATTERN,
            self.CROPGUARD_THUMBNAIL_PATTERN,
        )
        if not any(pattern.match(key) for pattern in patterns):
            raise ValueError(f"Invalid R2 key format: {key}")

    def upload_file(self, file_obj: IO[bytes], key: str, content_type: str) -> str:
        """Upload bytes/file object to R2. Returns public CDN URL."""
        self._validate_key(key)
        if self.uses_local_media_fallback():
            local_path = self._local_media_path(key)
            local_path.parent.mkdir(parents=True, exist_ok=True)
            with local_path.open("wb") as target:
                target.write(file_obj.read())
            return self._local_media_url(key)
        self.client.upload_fileobj(
            file_obj,
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return f"{self.public_base_url}/{key}"

    def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str,
        expires_in: int = 300,
        request=None,
        token: str | None = None,
    ) -> dict[str, Any]:
        """
        Generate a presigned PUT URL for direct browser-to-R2 uploads.
        Used for farmer photo uploads from the Flutter app.
        Returns {url: str, key: str, expires_in: int}
        """
        self._validate_key(key)
        if not (
            self.FARMER_PHOTO_PATTERN.match(key)
            or self.FARMER_NRC_FRONT_PATTERN.match(key)
            or self.FARMER_NRC_BACK_PATTERN.match(key)
            or self.CROPGUARD_DETECTION_PATTERN.match(key)
        ):
            raise ValueError("Presigned upload URLs are only allowed for farmer photo, farmer NRC, or cropguard detection keys")

        if self.uses_local_media_fallback():
            base_url = request.build_absolute_uri("/").rstrip("/") if request is not None else None
            if not token:
                raise ValueError("Local upload fallback requires a signed upload token")
            return {
                "url": self.build_local_upload_url(key, token, base_url=base_url),
                "key": key,
                "expires_in": expires_in,
            }

        url = self.client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires_in,
            HttpMethod="PUT",
        )
        return {"url": url, "key": key, "expires_in": expires_in}

    def delete_file(self, key: str) -> None:
        """Delete a file from R2."""
        self._validate_key(key)
        if self.uses_local_media_fallback():
            try:
                self._local_media_path(key).unlink()
            except FileNotFoundError:
                pass
            return
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def object_exists(self, key: str) -> bool:
        self._validate_key(key)
        if self.uses_local_media_fallback():
            return self._local_media_path(key).exists()
        if boto3 is None or not self.endpoint_url or not self.bucket:
            return False
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False
        except Exception as exc:
            logger.warning("R2 object existence check failed for key %s: %s", key, exc)
            return False

    def get_public_url(self, key: str, *, base_url: str | None = None) -> str:
        """Returns the public CDN URL for a stored key."""
        self._validate_key(key)
        if self.uses_local_media_fallback():
            return self._local_media_url(key, base_url=base_url)
        return f"{self.public_base_url}/{key}"


r2_storage = CloudflareR2Storage()
