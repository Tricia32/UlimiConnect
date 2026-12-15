"""Farmer business services."""

import hashlib
import hmac
import io
import json
import math
import secrets
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, timedelta, timezone as dt_timezone
from importlib import import_module
import logging
import re
from typing import Optional
from uuid import UUID

import qrcode
from auditlog.models import LogEntry
from django.conf import settings
from django.contrib.gis.geos import Point
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core import signing
from django.contrib.auth.hashers import make_password
from django.db import DataError, IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from apps.analytics.tasks import recompute_farmer_credit_score
from apps.notifications.services import SMSService
from apps.notifications.models import NotificationLog
from apps.core.exceptions import ZIAMISConnectionError, ZIAMISValidationError
from utils.audit import log_audit_event
from utils.domain_errors import ResourceNotFoundError

from .exceptions import AlreadyVerifiedError, FarmerAccountExistsError
from .models import Camp, Cooperative, District, Farmer, Province

logger = logging.getLogger(__name__)
User = get_user_model()


def _point_field_select_supported() -> bool:
    """Plain sqlite3 ORM cannot SELECT PointField; SpatiaLite and PostGIS can."""
    eng = (connection.settings_dict.get("ENGINE") or "").lower()
    return "postgis" in eng or "spatialite" in eng


def _defer_farmer_gps(qs):
    """Omit gps_location from SELECT when the DB backend is not spatial (dev sqlite)."""
    if not _point_field_select_supported():
        return qs.defer("gps_location")
    return qs


class DuplicateActiveFarmerError(Exception):
    pass


class FarmerRestorableError(Exception):
    pass


class InvalidNRCError(Exception):
    pass


class InvalidFarmerQRTokenError(Exception):
    pass


class ExpiredFarmerQRTokenError(Exception):
    pass


class FarmerService:
    NRC_REGEX = re.compile(r"^\d{6}/\d{2}/\d$")
    ZAMBIA_PHONE_REGEX = re.compile(r"^\+260[79]\d{8}$")
    MIN_REGISTRATION_AGE_YEARS = 18
    MAX_REGISTRATION_AGE_YEARS = 120
    ZAMBIA_LATITUDE_RANGE = (-19.0, -8.0)
    ZAMBIA_LONGITUDE_RANGE = (21.0, 35.0)
    QR_TOKEN_SALT = "ulimiconnect.farmers.qr"
    QR_TOKEN_MAX_AGE_SECONDS = 60 * 60 * 24 * 90
    QR_IMAGE_CACHE_TTL_SECONDS = 60 * 60
    QR_IMAGE_CACHE_PREFIX = "farmers:qr-code:png"
    QR_SCHEMA = "hmac-json-v1"
    LOCATION_HIERARCHY_CACHE_KEY = "locations:registration-hierarchy"
    LOCATION_CACHE_TTL_SECONDS = 60 * 60 * 12
    GPS_DISTANCE_WARNING_KM = 25

    @staticmethod
    def build_gps_location(longitude: float, latitude: float):
        # SpatiaLite reports vendor "sqlite" but supports GEOS Point on PointField.
        # Plain sqlite3 without GIS must use GeoJSON-compatible dict for mocked/JSON paths.
        if _point_field_select_supported():
            return Point(longitude, latitude, srid=4326)
        if connection.vendor == "sqlite":
            return {"type": "Point", "coordinates": [longitude, latitude]}
        return Point(longitude, latitude, srid=4326)

    @staticmethod
    def _market_price_value(record) -> Decimal:
        value = getattr(record, "price_zmw", None)
        if value is None:
            value = getattr(record, "price_per_kg", 0)
        return Decimal(value or 0)

    @staticmethod
    def _normalize_commodity(commodity: str) -> str:
        raw = str(commodity or "").strip()
        if not raw:
            return "MAIZE"

        slug = raw.replace("-", " ").replace("_", " ").strip().upper()
        direct = slug.replace(" ", "_")

        alias_map = {
            "MAIZE": "MAIZE",
            "GROUNDNUT": "GROUNDNUTS",
            "GROUNDNUTS": "GROUNDNUTS",
            "CASSAVA": "CASSAVA",
            "SOYA": "SOYA_BEANS",
            "SOY": "SOYA_BEANS",
            "SOYABEAN": "SOYA_BEANS",
            "SOYABEANS": "SOYA_BEANS",
            "SOYA_BEANS": "SOYA_BEANS",
            "SUNFLOWER": "SUNFLOWER",
            "WHEAT": "WHEAT",
        }

        return alias_map.get(direct, direct)

    @staticmethod
    def _storage():
        return getattr(import_module("config.storage"), "r2_storage")

    @staticmethod
    def _apply_gps_coordinates(data: dict) -> dict:
        gps_lat = data.pop("gps_lat", None)
        gps_lng = data.pop("gps_lng", None)
        if gps_lat is None or gps_lng is None:
            return data

        latitude = float(gps_lat)
        longitude = float(gps_lng)
        if not (-90 <= latitude <= 90):
            raise ValueError("Latitude must be between -90 and 90")
        if not (-180 <= longitude <= 180):
            raise ValueError("Longitude must be between -180 and 180")
        if not (
            FarmerService.ZAMBIA_LATITUDE_RANGE[0]
            <= latitude
            <= FarmerService.ZAMBIA_LATITUDE_RANGE[1]
        ):
            raise ValueError("Latitude must be within Zambia.")
        if not (
            FarmerService.ZAMBIA_LONGITUDE_RANGE[0]
            <= longitude
            <= FarmerService.ZAMBIA_LONGITUDE_RANGE[1]
        ):
            raise ValueError("Longitude must be within Zambia.")
        data["latitude"] = latitude
        data["longitude"] = longitude
        data["gps_location"] = FarmerService.build_gps_location(longitude, latitude)
        return data

    @staticmethod
    def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        radius_km = 6371.0
        delta_lat = math.radians(lat2 - lat1)
        delta_lon = math.radians(lon2 - lon1)
        a = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(math.radians(lat1))
            * math.cos(math.radians(lat2))
            * math.sin(delta_lon / 2) ** 2
        )
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        return radius_km * c

    @staticmethod
    def validate_gps_vs_camp(camp: Camp | None, latitude, longitude) -> dict | None:
        if camp is None or latitude is None or longitude is None:
            return None

        centroid_lat = getattr(camp, "approximate_centroid_lat", None)
        centroid_lng = getattr(camp, "approximate_centroid_lng", None)
        if centroid_lat is None or centroid_lng is None:
            return None

        distance_km = FarmerService.haversine_km(
            float(latitude),
            float(longitude),
            float(centroid_lat),
            float(centroid_lng),
        )
        if distance_km <= FarmerService.GPS_DISTANCE_WARNING_KM:
            return {
                "status": "ok",
                "distance_km": round(distance_km, 2),
                "camp_id": str(camp.id),
                "camp_name": camp.name,
            }

        return {
            "status": "warning",
            "distance_km": round(distance_km, 2),
            "camp_id": str(camp.id),
            "camp_name": camp.name,
            "message": (
                f"Captured GPS is {distance_km:.1f} km from the selected camp centroid for {camp.name}. "
                "Please confirm the farmer is assigned to the correct camp."
            ),
        }

    @staticmethod
    def _resolve_camp_from_location_data(data: dict, registered_by=None) -> Camp | None:
        explicit_camp = data.get("camp")
        if isinstance(explicit_camp, Camp):
            return explicit_camp

        camp_id = data.pop("camp_id", None)
        district_id = data.pop("district_id", None)
        province_id = data.pop("province_id", None)

        if camp_id:
            camp = (
                Camp.objects.select_related("district", "district__province")
                .filter(pk=camp_id)
                .first()
            )
            if camp is None:
                raise ValueError("Selected camp does not exist.")
            if district_id and str(camp.district_id) != str(district_id):
                raise ValueError(
                    "Selected camp does not belong to the selected district."
                )
            if province_id and str(camp.district.province_id) != str(province_id):
                raise ValueError(
                    "Selected camp does not belong to the selected province."
                )
            return camp

        registered_by_camp_id = getattr(registered_by, "camp_id", None)
        if registered_by_camp_id:
            camp = (
                Camp.objects.select_related("district", "district__province")
                .filter(pk=registered_by_camp_id)
                .first()
            )
            if camp is not None:
                return camp

        province_name = str(data.get("province") or "").strip()
        district_name = str(
            data.get("district") or data.get("district_text") or ""
        ).strip()
        camp_name = str(data.get("camp_extension") or "").strip()
        if not camp_name:
            return None

        queryset = Camp.objects.select_related("district", "district__province").filter(
            name__iexact=camp_name
        )
        if district_id:
            queryset = queryset.filter(district_id=district_id)
        elif district_name:
            queryset = queryset.filter(district__name__iexact=district_name)
        if province_id:
            queryset = queryset.filter(district__province_id=province_id)
        elif province_name:
            queryset = queryset.filter(district__province__name__iexact=province_name)

        matches = list(queryset[:2])
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(
                "Selected camp name matches multiple locations. Choose the camp from the filtered list."
            )
        return None

    @staticmethod
    def _apply_location_scope(
        data: dict, registered_by=None
    ) -> tuple[dict, Camp | None]:
        payload = dict(data)
        camp = FarmerService._resolve_camp_from_location_data(
            payload, registered_by=registered_by
        )

        if camp is None:
            location_catalog_available = Camp.objects.exists()
            location_fields_present = any(
                str(payload.get(key) or "").strip()
                for key in ("province", "district", "district_text", "camp_extension")
            )
            if location_catalog_available and location_fields_present:
                if registered_by is not None:
                    raise ValueError(
                        "Select a valid province, district, and camp combination."
                    )
            return payload, None

        payload["camp"] = camp
        payload["district_ref"] = camp.district
        payload["province"] = camp.district.province.name
        payload["district_text"] = camp.district.name
        payload["camp_extension"] = camp.name
        return payload, camp

    @staticmethod
    def _validate_nrc(nrc_number: str) -> str:
        normalized = nrc_number.strip().upper()
        if not FarmerService.NRC_REGEX.match(normalized):
            raise InvalidNRCError("Invalid NRC format")
        return normalized

    @staticmethod
    def _normalize_zambian_phone(phone_number: str, *, required: bool = True) -> str:
        raw = str(phone_number or "").strip().replace(" ", "").replace("-", "")
        if not raw:
            if required:
                raise ValueError("Phone number is required.")
            return ""
        if raw.startswith("+2600") and len(raw) == 14:
            raw = f"+260{raw[5:]}"
        elif raw.startswith("2600") and len(raw) == 13:
            raw = f"+260{raw[4:]}"
        elif raw.startswith("0"):
            raw = f"+260{raw[1:]}"
        elif raw.startswith("260"):
            raw = f"+{raw}"
        if not FarmerService.ZAMBIA_PHONE_REGEX.fullmatch(raw):
            raise ValueError("Phone number must be a valid Zambian mobile number.")
        return raw

    @staticmethod
    def _parse_birth_date(value) -> date | None:
        if value in (None, ""):
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return datetime.strptime(str(value), "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Date of birth must use YYYY-MM-DD format.") from exc

    @staticmethod
    def _age_years(birth_date: date, today: date | None = None) -> int:
        current_date = today or timezone.localdate()
        return (
            current_date.year
            - birth_date.year
            - ((current_date.month, current_date.day) < (birth_date.month, birth_date.day))
        )

    @staticmethod
    def _validate_birth_date(value) -> date | None:
        birth_date = FarmerService._parse_birth_date(value)
        if birth_date is None:
            return None
        today = timezone.localdate()
        if birth_date > today:
            raise ValueError("Date of birth cannot be in the future.")
        age = FarmerService._age_years(birth_date, today)
        if age < FarmerService.MIN_REGISTRATION_AGE_YEARS:
            raise ValueError("Farmer must be at least 18 years old to register.")
        if age > FarmerService.MAX_REGISTRATION_AGE_YEARS:
            raise ValueError("Farmer age cannot be greater than 120 years.")
        return birth_date

    @staticmethod
    def _decimal_value(value, field_name: str) -> Decimal | None:
        if value in (None, ""):
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} must be a valid number.") from exc

    @staticmethod
    def _validate_land_pair(data: dict, total_key: str, cultivated_key: str) -> None:
        total = FarmerService._decimal_value(data.get(total_key), total_key)
        cultivated = FarmerService._decimal_value(data.get(cultivated_key), cultivated_key)
        if total is not None:
            if total < 0:
                raise ValueError("Total land cannot be negative.")
            data[total_key] = total
        if cultivated is not None:
            if cultivated < 0:
                raise ValueError("Cultivated land cannot be negative.")
            data[cultivated_key] = cultivated
        if total is not None and cultivated is not None and cultivated > total:
            raise ValueError("Cultivated land cannot be greater than total land.")

    @staticmethod
    def _validate_registration_data(data: dict) -> dict:
        for field_name in ("first_name", "last_name"):
            if not str(data.get(field_name) or "").strip():
                raise ValueError(f"{field_name.replace('_', ' ').title()} is required.")
            data[field_name] = str(data[field_name]).strip()

        data["phone_number"] = FarmerService._normalize_zambian_phone(
            data.get("phone_number"), required=True
        )
        if data.get("mobile_money_number"):
            data["mobile_money_number"] = FarmerService._normalize_zambian_phone(
                data.get("mobile_money_number"), required=False
            )
        if data.get("nominee_phone_number"):
            data["nominee_phone_number"] = FarmerService._normalize_zambian_phone(
                data.get("nominee_phone_number"), required=False
            )
        if data.get("nominee_mobile_money_number"):
            data["nominee_mobile_money_number"] = FarmerService._normalize_zambian_phone(
                data.get("nominee_mobile_money_number"), required=False
            )
        if data.get("nominee_nrc"):
            data["nominee_nrc"] = FarmerService._validate_nrc(data["nominee_nrc"])
        if "date_of_birth" in data:
            data["date_of_birth"] = FarmerService._validate_birth_date(
                data.get("date_of_birth")
            )

        FarmerService._validate_land_pair(data, "total_land_hectares", "cultivated_hectares")
        FarmerService._validate_land_pair(data, "total_land_ha", "cultivated_ha")

        has_lat = data.get("gps_lat") not in (None, "")
        has_lng = data.get("gps_lng") not in (None, "")
        if has_lat != has_lng:
            raise ValueError("Both GPS latitude and longitude are required when capturing GPS.")

        return data

    @staticmethod
    @transaction.atomic
    def register_farmer(data: dict, registered_by) -> Farmer:
        data = dict(data)
        biometric_verification = data.pop("biometric_verification", {}) or {}
        nrc_front_key = data.pop("nrc_front_image_key", None) or ""
        nrc_back_key = data.pop("nrc_back_image_key", None) or ""
        nrc_number = FarmerService._validate_nrc(data["nrc_number"])
        data = FarmerService._validate_registration_data(data)

        existing = _defer_farmer_gps(
            Farmer.all_objects.filter(nrc_number=nrc_number)
        ).first()
        if existing and not existing.is_deleted:
            raise DuplicateActiveFarmerError(
                "Active farmer with this NRC already exists"
            )
        if existing and existing.is_deleted:
            raise FarmerRestorableError(
                "Farmer exists in deleted state and can be restored"
            )

        data = FarmerService._apply_gps_coordinates(data)
        data, camp = FarmerService._apply_location_scope(
            data, registered_by=registered_by
        )
        # Fields from older clients that no longer exist on the model.
        for legacy_field in ("is_informally_employed", "is_civil_servant", "fisp_status", "cac", "cac_id", "satellite_depot"):
            data.pop(legacy_field, None)

        data["nrc_number"] = nrc_number
        data["registered_by"] = registered_by
        farmer = Farmer.objects.create(**data)
        gps_validation = FarmerService.validate_gps_vs_camp(
            camp, data.get("latitude"), data.get("longitude")
        )
        warnings = []
        if gps_validation and gps_validation.get("status") == "warning":
            warnings.append(gps_validation["message"])

        log_audit_event(
            "farmer_registered",
            farmer_id=farmer.id,
            registered_by_id=getattr(registered_by, "id", None),
            district=farmer.district,
            province=farmer.province_name,
        )
        if nrc_front_key or nrc_back_key:
            farmer = FarmerService.finalize_nrc_photos(
                farmer, nrc_front_key, nrc_back_key
            )
        face_template = biometric_verification.get("face_template") or []
        if face_template:
            from .biometric_service import enroll_farmer

            farmer = enroll_farmer(farmer, face_template)

        farmer._registration_warnings = warnings
        farmer._gps_validation = gps_validation
        return farmer

    @staticmethod
    def get_registration_locations() -> dict:
        cached = cache.get(FarmerService.LOCATION_HIERARCHY_CACHE_KEY)
        if cached is not None:
            return cached

        provinces = Province.objects.prefetch_related("districts__camps").order_by(
            "name"
        )
        payload = {
            "towns_available": False,
            "provinces": [
                {
                    "id": str(province.id),
                    "label": province.name,
                    "value": province.name,
                    "code": province.code,
                    "districts": [
                        {
                            "id": str(district.id),
                            "label": district.name,
                            "value": district.name,
                            "code": district.code,
                            "camps": [
                                {
                                    "id": str(camp.id),
                                    "value": str(camp.id),
                                    "label": camp.name,
                                    "displayLabel": camp.name,
                                    "campName": camp.name,
                                    "campCode": camp.camp_code,
                                }
                                for camp in district.camps.all().order_by("name")
                            ],
                        }
                        for district in province.districts.all().order_by("name")
                    ],
                }
                for province in provinces
            ],
        }
        cache.set(
            FarmerService.LOCATION_HIERARCHY_CACHE_KEY,
            payload,
            timeout=FarmerService.LOCATION_CACHE_TTL_SECONDS,
        )
        return payload

    @staticmethod
    def get_presigned_photo_upload_url(farmer_id: UUID | str, request=None) -> dict:
        storage = FarmerService._storage()
        key = storage.farmer_photo_key(farmer_id)
        token = None
        if request is not None and storage.uses_local_media_fallback():
            from django.core import signing

            token = signing.dumps(
                {"key": key, "content_type": "image/jpeg"}, salt="direct-media-upload"
            )
        payload = storage.generate_presigned_upload_url(
            key=key,
            content_type="image/jpeg",
            request=request,
            token=token,
        )
        return {
            "upload_url": payload["url"],
            "key": payload["key"],
            "expires_in": payload["expires_in"],
        }

    @staticmethod
    @transaction.atomic
    def confirm_photo_upload(farmer_id: UUID | str) -> Farmer:
        farmer = _defer_farmer_gps(
            Farmer.objects.filter(pk=farmer_id, is_deleted=False)
        ).get()
        storage = FarmerService._storage()
        key = storage.farmer_photo_key(farmer.id)
        exists = False
        try:
            exists = bool(storage.object_exists(key))
        except Exception:
            exists = False

        public_url = None
        try:
            public_url = storage.get_public_url(key)
        except Exception:
            public_url = None

        if not exists and not public_url:
            raise ResourceNotFoundError("Uploaded farmer photo not found")

        if not public_url:
            public_url = storage.get_public_url(key)

        farmer.photo_r2_key = key
        farmer.photo_url = public_url
        farmer.save(update_fields=["photo_url", "photo_r2_key", "updated_at"])
        log_audit_event(
            "farmer_photo_confirmed",
            farmer_id=farmer.id,
            photo_r2_key=farmer.photo_r2_key,
        )
        return farmer

    @staticmethod
    @transaction.atomic
    def finalize_nrc_photos(farmer: Farmer, nrc_front_key: str, nrc_back_key: str) -> Farmer:
        """Finalize NRC photo keys after farmer creation. Keys may be temp UUIDs from anonymous upload."""
        storage = FarmerService._storage()
        updated = False
        if nrc_front_key:
            try:
                url = storage.get_public_url(nrc_front_key)
                farmer.nrc_front_r2_key = nrc_front_key
                farmer.nrc_front_image_url = url
                updated = True
            except Exception:
                pass
        if nrc_back_key:
            try:
                url = storage.get_public_url(nrc_back_key)
                farmer.nrc_back_r2_key = nrc_back_key
                farmer.nrc_back_image_url = url
                updated = True
            except Exception:
                pass
        if updated:
            farmer.save(update_fields=[
                "nrc_front_r2_key", "nrc_front_image_url",
                "nrc_back_r2_key", "nrc_back_image_url",
                "updated_at",
            ])
        return farmer

    @staticmethod
    def search_by_nrc(nrc) -> Farmer | None:
        nrc_number = nrc.strip().upper()
        try:
            return _defer_farmer_gps(
                Farmer.objects.filter(nrc_number=nrc_number)
            ).get()
        except Farmer.DoesNotExist:
            return None

    @staticmethod
    def get_by_nrc(nrc: str) -> Farmer | None:
        """Return active (non-deleted) farmer by NRC, or None if missing."""
        normalized = str(nrc or "").strip().replace(" ", "").upper()
        if not normalized:
            return None
        return (
            _defer_farmer_gps(
                Farmer.objects.filter(nrc_number=normalized, is_deleted=False)
            )
            .select_related("registered_by", "camp", "user")
            .first()
        )

    @staticmethod
    @transaction.atomic
    def soft_delete(farmer_id, deleted_by) -> None:
        farmer = _defer_farmer_gps(
            Farmer.objects.filter(pk=farmer_id, is_deleted=False)
        ).get()
        if farmer.photo_r2_key:
            FarmerService._storage().delete_file(farmer.photo_r2_key)
        farmer.is_deleted = True
        farmer.deleted_by = deleted_by
        farmer.deleted_at = timezone.now()
        farmer.save(
            update_fields=["is_deleted", "deleted_by", "deleted_at", "updated_at"]
        )
        log_audit_event(
            "farmer_soft_deleted",
            farmer_id=farmer.id,
            deleted_by_id=getattr(deleted_by, "id", None),
        )

    @staticmethod
    def verify_farmer(farmer_id, officer) -> Farmer:
        user_account_created = False
        temporary_password = None

        with transaction.atomic():
            farmer = _defer_farmer_gps(
                Farmer.objects.select_for_update().filter(
                    pk=farmer_id, is_deleted=False
                )
            ).get()

            if farmer.is_verified:
                raise AlreadyVerifiedError("Farmer is already verified.")

            if officer.role not in ["camp_extension_officer", "moderator", "system_admin"]:
                raise PermissionError("Only extension officers and moderators can verify farmers.")

            if officer.role in {"camp_extension_officer", "moderator"}:
                if not officer.district_id:
                    raise PermissionError(
                        "Your account is missing a district assignment."
                    )
                farmer_district_id = (
                    getattr(getattr(farmer, "camp", None), "district_id", None)
                    or farmer.district_ref_id
                )
                if farmer_district_id and str(farmer_district_id) != str(
                    officer.district_id
                ):
                    raise PermissionError(
                        "You can only verify farmers in your own district."
                    )

            farmer.is_verified = True
            farmer.verification_status = "VERIFIED"
            farmer.verified_by = officer
            farmer.verified_at = timezone.now()
            farmer.rejection_reason = ""
            farmer.rejected_by = None
            farmer.rejected_at = None
            farmer.save(
                update_fields=[
                    "is_verified",
                    "verification_status",
                    "verified_by",
                    "verified_at",
                    "rejection_reason",
                    "rejected_by",
                    "rejected_at",
                    "updated_at",
                ]
            )

            if getattr(farmer, "user", None) is None:
                auth_services = import_module("apps.authentication.services")
                temporary_password = (
                    auth_services.UserCreationService._generate_temporary_password()
                )
                phone_clean = farmer.phone_number.replace("+", "").replace(" ", "")
                farmer_user = User.objects.create_user(
                    email=f"{phone_clean}@farmer.ulimiconnect.internal",
                    full_name=f"{farmer.first_name} {farmer.last_name}".strip(),
                    phone_number=farmer.phone_number,
                    role="farmer",
                    password=temporary_password,
                    is_active=True,
                    must_change_password=True,
                    created_by=officer,
                    district_id=getattr(
                        getattr(farmer, "camp", None), "district_id", None
                    ),
                    camp_id=farmer.camp_id,
                    province=farmer.province_name,
                    district=farmer.district_name,
                    camp_extension=farmer.camp_name,
                )
                farmer.user = farmer_user
                farmer.save(update_fields=["user", "updated_at"])
                user_account_created = True

            if farmer.cooperative_id:
                cooperative = farmer.cooperative
                if cooperative is not None:
                    if (
                        cooperative.leader_id is None
                        or cooperative.leader_id == farmer.id
                    ):
                        cooperative.leader = farmer
                        if cooperative.leader_user_id is None and farmer.user_id:
                            cooperative.leader_user = farmer.user
                        cooperative.save(update_fields=["leader", "leader_user"])

            _pin = f"{secrets.randbelow(10000):04d}"
            _hashed = make_password(_pin)
            Farmer.objects.filter(pk=farmer.pk).update(
                pin_hash=_hashed,
                is_default_pin=True,
            )

            verified_at = farmer.verified_at
            farmer_name = farmer.first_name
            phone_number = farmer.phone_number
            verifier_name = officer.full_name
            farmer_pin = _pin
            farmer_ref = farmer

            def on_commit_actions():
                try:
                    password_message = ""
                    if temporary_password:
                        password_message = (
                            f" Use your registered phone number and temporary password {temporary_password} to sign in, then complete OTP verification on this phone number. "
                            "You will be asked to change the password on first login."
                        )
                    SMSService.send(
                        phone_number,
                        (
                            f"Congratulations {farmer_name}! Your Ulimi Connect registration has been verified by {verifier_name}. "
                            f"Your USSD PIN is {farmer_pin}. Change it on first login.{password_message} "
                            "Dial *384*2# or download the Ulimi Connect app."
                        ),
                    )
                except Exception:
                    logger.exception(
                        "Farmer verification SMS dispatch failed for farmer %s",
                        farmer_ref.id,
                    )

                try:
                    recompute_farmer_credit_score.delay(str(farmer_ref.id))
                except Exception:
                    logger.exception(
                        "Failed to enqueue credit score recompute for farmer %s",
                        farmer_ref.id,
                    )

            transaction.on_commit(on_commit_actions)

            log_audit_event(
                "FARMER_VERIFIED",
                actor_id=officer.id,
                farmer_id=farmer.id,
                nrc=farmer.nrc_number,
                camp=farmer.camp_name,
                verified_at=verified_at.isoformat() if verified_at else None,
                user_account_created=user_account_created,
            )
            LogEntry.objects.log_create(
                farmer,
                force_log=True,
                action=LogEntry.Action.UPDATE,
                actor=officer,
                actor_email=getattr(officer, "email", None),
                changes={
                    "FARMER_VERIFIED": {
                        "farmer_id": str(farmer.id),
                        "nrc": farmer.nrc_number,
                        "camp": farmer.camp_name,
                        "verified_at": verified_at.isoformat() if verified_at else None,
                        "user_account_created": user_account_created,
                    }
                },
                additional_data={
                    "farmer_id": str(farmer.id),
                    "nrc": farmer.nrc_number,
                    "camp": farmer.camp_name,
                    "verified_at": verified_at.isoformat() if verified_at else None,
                },
            )

        farmer._user_account_created = user_account_created
        farmer._sms_sent = bool(farmer.phone_number)
        return farmer

    @staticmethod
    def reject_farmer(farmer_id, rejected_by, reason: str) -> Farmer:
        if rejected_by.role not in ["camp_extension_officer", "moderator", "system_admin"]:
            raise PermissionError("Only extension officers and moderators can reject farmers.")

        with transaction.atomic():
            farmer = _defer_farmer_gps(
                Farmer.objects.select_for_update().filter(
                    pk=farmer_id, is_deleted=False
                )
            ).get()
            if rejected_by.role in {"camp_extension_officer", "moderator"}:
                if not rejected_by.district_id:
                    raise PermissionError(
                        "Your account is missing a district assignment."
                    )
                farmer_district_id = (
                    getattr(getattr(farmer, "camp", None), "district_id", None)
                    or farmer.district_ref_id
                )
                if farmer_district_id and str(farmer_district_id) != str(
                    rejected_by.district_id
                ):
                    raise PermissionError(
                        "You can only reject farmers in your own district."
                    )

            farmer.is_verified = False
            farmer.verification_status = "REJECTED"
            farmer.rejection_reason = str(reason or "").strip()
            farmer.rejected_by = rejected_by
            farmer.rejected_at = timezone.now()
            farmer.verified_by = None
            farmer.verified_at = None
            farmer.save(
                update_fields=[
                    "is_verified",
                    "verification_status",
                    "rejection_reason",
                    "rejected_by",
                    "rejected_at",
                    "verified_by",
                    "verified_at",
                    "updated_at",
                ]
            )

            phone_number = farmer.phone_number
            rejection_reason = farmer.rejection_reason

            def on_commit_actions():
                try:
                    SMSService.send(
                        phone_number,
                        (
                            "Your Ulimi Connect registration was not approved. "
                            f"Reason: {rejection_reason}. Contact your CEO for assistance."
                        ),
                    )
                except Exception:
                    logger.exception(
                        "Farmer rejection SMS dispatch failed for farmer %s", farmer.id
                    )

            transaction.on_commit(on_commit_actions)
            rejected_at = farmer.rejected_at
            log_audit_event(
                "FARMER_REJECTED",
                actor_id=rejected_by.id,
                farmer_id=farmer.id,
                reason=rejection_reason,
                rejected_at=rejected_at.isoformat() if rejected_at else None,
            )
        farmer._sms_sent = bool(farmer.phone_number)
        return farmer

    @staticmethod
    def get_by_nrc(nrc_number: str) -> Optional[Farmer]:
        return FarmerService.search_by_nrc(nrc_number)

    @staticmethod
    def get_farmer(farmer_id: UUID | str) -> Farmer:
        try:
            return _defer_farmer_gps(
                Farmer.objects.select_related(
                    "camp", "camp__district", "camp__district__province", "user"
                ).filter(
                    pk=farmer_id,
                    is_deleted=False,
                )
            ).get()
        except Farmer.DoesNotExist as exc:
            raise ResourceNotFoundError("Farmer not found.") from exc

    @staticmethod
    def _status_label(value: str) -> str:
        return value.replace("_", " ").title() if value else "—"

    @staticmethod
    def _format_amount(amount, currency: str = "ZMW") -> str:
        decimal_amount = Decimal(amount or 0)
        return f"{currency} {decimal_amount:,.2f}"

    @staticmethod
    def _format_date(value) -> str:
        if not value:
            return "—"
        return value.strftime("%d %b %Y")

    @staticmethod
    def _format_datetime(value) -> str:
        if not value:
            return "—"
        return value.strftime("%d %b %Y, %H:%M")

    @staticmethod
    def _relative_time(value) -> str:
        if not value:
            return "just now"

        current_time = timezone.now()
        if timezone.is_naive(value):
            value = timezone.make_aware(value, timezone.get_current_timezone())

        delta = current_time - value
        seconds = max(int(delta.total_seconds()), 0)
        if seconds < 60:
            return "just now"
        if seconds < 3600:
            minutes = seconds // 60
            return f"{minutes}m ago"
        if seconds < 86400:
            hours = seconds // 3600
            return f"{hours}h ago"
        days = seconds // 86400
        return f"{days}d ago"

    @staticmethod
    def _avatar_initials(farmer: Farmer) -> str:
        initials = "".join(
            part[:1].upper() for part in [farmer.first_name, farmer.last_name] if part
        )
        return initials[:2] or "AG"

    @staticmethod
    def _wallet_provider_key(payment) -> str:
        if payment is None:
            return "bank"

        metadata = payment.metadata or {}
        wallet_provider = str(metadata.get("wallet_provider", "")).lower()
        if wallet_provider in {"mtn", "airtel", "bank", "lenco", "lipila"}:
            return wallet_provider

        if payment.provider == "BANK_TRANSFER":
            return "bank"

        return "lipila"

    @staticmethod
    def _latest_farmer_profile(user) -> Farmer:
        return _defer_farmer_gps(
            Farmer.objects.select_related("user").filter(user=user)
        ).get()

    @staticmethod
    def _qr_signature_message(payload: dict) -> bytes:
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )

    @staticmethod
    def _qr_signature(payload: dict) -> str:
        secret = str(getattr(settings, "QR_SECRET_KEY", settings.SECRET_KEY)).encode(
            "utf-8"
        )
        return hmac.new(
            secret, FarmerService._qr_signature_message(payload), hashlib.sha256
        ).hexdigest()

    @staticmethod
    def _build_qr_payload(farmer: Farmer) -> dict:
        issued_at = timezone.now()
        expires_at = issued_at + timedelta(
            seconds=FarmerService.QR_TOKEN_MAX_AGE_SECONDS
        )
        payload = {
            "v": 1,
            "typ": "farmer_id",
            "fid": str(farmer.id),
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        return {
            **payload,
            "sig": FarmerService._qr_signature(payload),
        }

    @staticmethod
    def _serialize_qr_payload(payload: dict) -> str:
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _parse_qr_payload(qr_data: str) -> dict:
        try:
            payload = json.loads(qr_data)
        except json.JSONDecodeError as exc:
            raise InvalidFarmerQRTokenError("QR code payload is invalid.") from exc

        if not isinstance(payload, dict):
            raise InvalidFarmerQRTokenError("QR code payload is invalid.")
        return payload

    @staticmethod
    def _camp_name(farmer: Farmer) -> str:
        if farmer.camp_id and farmer.camp is not None:
            return farmer.camp.name
        return farmer.camp_extension or "—"

    @staticmethod
    def _district_name(farmer: Farmer) -> str:
        return farmer.district or "—"

    @staticmethod
    def _active_farmer_for_qr(farmer_id: UUID | str) -> Farmer:
        try:
            return _defer_farmer_gps(
                Farmer.objects.select_related(
                    "user", "camp", "camp__district", "camp__district__province"
                ).filter(
                    pk=farmer_id,
                    is_deleted=False,
                )
            ).get()
        except Farmer.DoesNotExist as exc:
            raise ResourceNotFoundError("Farmer not found.") from exc

    @staticmethod
    def get_qr_scan_candidate(qr_data: str) -> Optional[Farmer]:
        try:
            payload = FarmerService._parse_qr_payload(qr_data)
        except InvalidFarmerQRTokenError:
            return None

        farmer_id = payload.get("fid")
        if not farmer_id:
            return None

        return _defer_farmer_gps(
            Farmer.all_objects.select_related("user", "camp", "camp__district").filter(
                pk=farmer_id
            )
        ).first()

    @staticmethod
    def log_qr_scan_attempt(
        *,
        qr_data: str,
        actor=None,
        farmer: Optional[Farmer] = None,
        success: bool,
        detail: str,
        remote_addr: Optional[str] = None,
        remote_port: Optional[int] = None,
    ) -> None:
        payload_preview = qr_data[:240]
        additional_data = {
            "schema": FarmerService.QR_SCHEMA,
            "success": success,
            "detail": detail,
            "scanned_at": timezone.now().isoformat(),
            "qr_data_preview": payload_preview,
            "farmer_id": str(farmer.id) if farmer else None,
        }

        log_audit_event(
            "farmer_qr_scan_attempt",
            actor_id=getattr(actor, "id", None),
            farmer_id=str(farmer.id) if farmer else None,
            success=success,
            detail=detail,
            remote_addr=remote_addr,
            remote_port=remote_port,
        )

        if farmer is None:
            return

        LogEntry.objects.log_create(
            farmer,
            force_log=True,
            action=LogEntry.Action.ACCESS,
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            actor_email=getattr(actor, "email", None),
            remote_addr=remote_addr,
            remote_port=remote_port,
            changes={
                "qr_scan": {
                    "success": success,
                    "detail": detail,
                }
            },
            additional_data=additional_data,
        )

    @staticmethod
    def generate_qr_code(farmer_id: UUID | str) -> bytes:
        farmer = FarmerService._active_farmer_for_qr(farmer_id)
        cache_key = f"{FarmerService.QR_IMAGE_CACHE_PREFIX}:{farmer.id}"
        cached = cache.get(cache_key)
        if cached:
            return cached

        qr_payload = FarmerService._serialize_qr_payload(
            FarmerService._build_qr_payload(farmer)
        )
        qr_image = qrcode.make(qr_payload)
        buffer = io.BytesIO()
        qr_image.save(buffer, format="PNG")
        image_bytes = buffer.getvalue()
        cache.set(
            cache_key, image_bytes, timeout=FarmerService.QR_IMAGE_CACHE_TTL_SECONDS
        )
        return image_bytes

    @staticmethod
    def verify_qr_code(qr_data: str) -> dict:
        payload = FarmerService._parse_qr_payload(qr_data)
        signature = str(payload.pop("sig", "") or "")
        if not signature:
            raise InvalidFarmerQRTokenError("QR code signature is missing.")

        expected_signature = FarmerService._qr_signature(payload)
        if not hmac.compare_digest(signature, expected_signature):
            raise InvalidFarmerQRTokenError("QR code signature is invalid.")

        farmer_id = payload.get("fid")
        if not farmer_id or payload.get("typ") != "farmer_id":
            raise InvalidFarmerQRTokenError("QR code payload is malformed.")

        expires_at = datetime.fromtimestamp(
            int(payload.get("exp", 0)), tz=dt_timezone.utc
        )
        if expires_at <= timezone.now():
            raise ExpiredFarmerQRTokenError("QR code has expired.")

        farmer = FarmerService._active_farmer_for_qr(farmer_id)
        scanned_at = timezone.now().isoformat()
        farmer_reference = farmer.farmer_id_display or str(farmer.id)

        return {
            "valid": True,
            "verified": bool(farmer.is_verified),
            "farmer_id": str(farmer.id),
            "farmer_reference": farmer_reference,
            "name": farmer.full_name,
            "camp": FarmerService._camp_name(farmer),
            "district": FarmerService._district_name(farmer),
            "nrc": farmer.nrc_number,
            "scanned_at": scanned_at,
            "schema": FarmerService.QR_SCHEMA,
            "farmer": {
                "id": str(farmer.id),
                "farmerId": farmer_reference,
                "fullName": farmer.full_name,
                "nrc": farmer.nrc_number,
                "district": FarmerService._district_name(farmer),
                "camp": FarmerService._camp_name(farmer),
                "verified": bool(farmer.is_verified),
            },
        }

    @staticmethod
    def generate_farmer_qr_token(farmer: Farmer) -> dict:
        issued_at = timezone.now()
        expires_at = issued_at + timedelta(
            seconds=FarmerService.QR_TOKEN_MAX_AGE_SECONDS
        )
        payload = {
            "v": 1,
            "typ": "farmer_id",
            "fid": str(farmer.id),
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        token = signing.dumps(payload, salt=FarmerService.QR_TOKEN_SALT, compress=True)
        return {
            "token": token,
            "expiresAt": expires_at.isoformat(),
            "schema": "signed-v1",
        }

    @staticmethod
    def verify_farmer_qr_token(token: str) -> dict:
        try:
            payload = signing.loads(
                token,
                salt=FarmerService.QR_TOKEN_SALT,
                max_age=FarmerService.QR_TOKEN_MAX_AGE_SECONDS,
            )
        except signing.SignatureExpired as exc:
            raise ExpiredFarmerQRTokenError("QR token has expired.") from exc
        except signing.BadSignature as exc:
            raise InvalidFarmerQRTokenError("QR token is invalid.") from exc

        farmer_id = payload.get("fid")
        if not farmer_id:
            raise InvalidFarmerQRTokenError("QR token payload is malformed.")

        try:
            farmer = _defer_farmer_gps(
                Farmer.objects.select_related("user").filter(
                    pk=farmer_id, is_deleted=False
                )
            ).get()
        except Farmer.DoesNotExist as exc:
            raise ResourceNotFoundError("Farmer not found for QR token.") from exc

        expires_at = datetime.fromtimestamp(
            int(payload.get("exp", 0)), tz=dt_timezone.utc
        )
        return {
            "valid": True,
            "token": {
                "v": payload.get("v", 1),
                "typ": payload.get("typ", "farmer_id"),
                "fid": str(farmer.id),
                "exp": expires_at.isoformat(),
            },
            "farmer": {
                "id": str(farmer.id),
                "farmerId": farmer.farmer_id_display or str(farmer.id),
                "fullName": farmer.full_name,
                "nrc": farmer.nrc_number,
                "district": farmer.district or "—",
                "camp": farmer.camp_extension or "—",
                "verified": bool(farmer.is_verified),
            },
        }

    @staticmethod
    def _reference_price(prices: list, latest_price: Decimal) -> Decimal:
        """Average of the recent price history, used as the comparison baseline."""
        values = [FarmerService._market_price_value(item) for item in prices]
        values = [value for value in values if value > 0]
        if not values:
            return latest_price
        return (sum(values, Decimal("0")) / len(values)).quantize(Decimal("0.01"))

    @staticmethod
    def _market_card_payload(commodity: str, prices: list) -> dict:
        latest_price = (
            FarmerService._market_price_value(prices[-1]) if prices else Decimal("0")
        )
        previous_price = (
            FarmerService._market_price_value(prices[-2])
            if len(prices) > 1
            else latest_price
        )
        variance = (
            Decimal("0")
            if previous_price == 0
            else ((latest_price - previous_price) / previous_price) * 100
        )
        reference_price = FarmerService._reference_price(prices, latest_price)
        premium_ratio = (
            Decimal("0")
            if reference_price == 0
            else (latest_price - reference_price) / reference_price
        )

        return {
            "name": commodity.title(),
            "icon": "🌽" if commodity.lower() == "maize" else "🌾",
            "commodity": commodity.title(),
            "referencePrice": FarmerService._format_amount(reference_price),
            "openMarket": FarmerService._format_amount(latest_price),
            "referencePriceValue": float(reference_price),
            "openMarketValue": float(latest_price),
            "reference_price": float(reference_price),
            "open_market_price": float(latest_price),
            "history": [
                float(FarmerService._market_price_value(item)) for item in prices
            ]
            or [0],
            "premiumRatio": float(premium_ratio),
            "premiumLabel": f"{variance:+.1f}%",
            "variance": f"{variance:+.1f}%",
            "trendDir": "up" if variance > 0 else "down" if variance < 0 else "neutral",
        }

    @staticmethod
    def _build_market_snapshot(farmer: Farmer) -> dict:
        market_price_model = getattr(
            import_module("apps.market_prices.models"), "MarketPrice"
        )

        commodity = (farmer.primary_crop or "Maize").strip() or "Maize"
        normalized_commodity = FarmerService._normalize_commodity(commodity)
        queryset = market_price_model.objects.filter(commodity=normalized_commodity)
        if not queryset.exists():
            queryset = market_price_model.objects.filter(commodity__iexact=commodity)
        if farmer.province:
            province_queryset = queryset.filter(province__iexact=farmer.province)
            if province_queryset.exists():
                queryset = province_queryset

        prices = list(queryset.order_by("-recorded_at")[:9])
        prices.reverse()

        if not prices:
            return {
                "crop": commodity.title(),
                "referencePrice": "ZMW 0.00 / kg",
                "openMarket": "ZMW 0.00 / kg",
                "varianceLabel": "0.0%",
                "history": [0],
            }

        history = [float(FarmerService._market_price_value(item)) for item in prices]
        latest_price = FarmerService._market_price_value(prices[-1])
        previous_price = (
            FarmerService._market_price_value(prices[-2])
            if len(prices) > 1
            else latest_price
        )
        variance = (
            Decimal("0")
            if previous_price == 0
            else ((latest_price - previous_price) / previous_price) * 100
        )
        reference_price = FarmerService._reference_price(prices, latest_price)

        return {
            "crop": commodity.title(),
            "referencePrice": FarmerService._format_amount(reference_price) + " / kg",
            "openMarket": FarmerService._format_amount(latest_price) + " / kg",
            "varianceLabel": f"{variance:+.1f}%",
            "history": history,
        }

    @staticmethod
    def _listing_model():
        return getattr(import_module("apps.marketplace.models"), "ProduceListing")

    @staticmethod
    def _listing_quantity_label(listing) -> str:
        return f"{Decimal(listing.quantity):,.2f} {listing.get_unit_display()}"

    @staticmethod
    def build_farmer_activity_timeline(farmer_pk, *, limit: int = 100) -> list:
        """Ordered activity events (listings, payments) for `/farmers/{id}/activity-timeline/`."""
        farmer = (
            _defer_farmer_gps(
                Farmer.objects.prefetch_related("payments").filter(
                    pk=farmer_pk, is_deleted=False
                )
            ).first()
        )
        if farmer is None:
            raise Farmer.DoesNotExist
        items = []
        for listing in FarmerService._listing_model().objects.filter(farmer=farmer).order_by("-created_at"):
            items.append(
                {
                    "id": f"listing-{listing.id}",
                    "kind": "LISTING",
                    "reference": listing.reference_code,
                    "label": listing.produce_name,
                    "status": FarmerService._status_label(listing.status),
                    "amount": FarmerService._listing_quantity_label(listing),
                    "timestamp": listing.created_at.isoformat() if listing.created_at else None,
                    "sort_key": listing.created_at,
                }
            )
        for payment in farmer.payments.order_by("-created_at"):
            items.append(
                {
                    "id": f"payment-{payment.id}",
                    "kind": "PAYMENT",
                    "reference": payment.description or payment.provider_reference or "",
                    "label": payment.get_provider_display(),
                    "status": FarmerService._status_label(payment.status),
                    "amount": FarmerService._format_amount(payment.amount, payment.currency),
                    "timestamp": payment.created_at.isoformat() if payment.created_at else None,
                    "sort_key": payment.created_at,
                }
            )
        items.sort(key=lambda row: row["sort_key"] or timezone.now(), reverse=True)
        out = []
        for row in items[:limit]:
            cleaned = {k: v for k, v in row.items() if k != "sort_key"}
            out.append(cleaned)
        return out

    @staticmethod
    def build_portal_session(user) -> dict:
        farmer = _defer_farmer_gps(
            Farmer.objects.select_related("user")
            .prefetch_related("payments")
            .filter(user=user)
        ).get()

        unread_since = timezone.now() - timedelta(days=30)
        phone = getattr(user, "phone_number", "") or ""
        email = getattr(user, "email", "") or ""
        qfilter = None
        if phone:
            qfilter = Q(recipient_phone=phone)
        if email:
            eq = Q(recipient_email=email)
            qfilter = eq if qfilter is None else (qfilter | eq)
        unread_notification_count = (
            NotificationLog.objects.filter(qfilter, created_at__gte=unread_since).count()
            if qfilter is not None
            else 0
        )

        latest_payment = farmer.payments.order_by("-created_at").first()
        listing_model = FarmerService._listing_model()
        listings = listing_model.objects.filter(farmer=farmer)
        latest_listing = listings.order_by("-created_at").first()
        active_listing_count = listings.filter(status=listing_model.Status.ACTIVE).count()
        open_inquiry_count = (
            getattr(import_module("apps.marketplace.models"), "ListingInquiry")
            .objects.filter(listing__farmer=farmer, status="OPEN")
            .count()
        )

        notifications = []
        activity_items = []

        if latest_listing is not None:
            listing_status = FarmerService._status_label(latest_listing.status)
            notifications.append(
                {
                    "id": f"listing-{latest_listing.id}",
                    "title": "Listing update",
                    "copy": f"Your {latest_listing.produce_name} listing is {listing_status.lower()}.",
                    "time": FarmerService._relative_time(latest_listing.updated_at),
                }
            )
            activity_items.append(
                {
                    "id": f"listing-{latest_listing.id}",
                    "type": "Listing",
                    "reference": latest_listing.reference_code,
                    "date": FarmerService._format_date(latest_listing.created_at),
                    "status": listing_status,
                    "amount": FarmerService._listing_quantity_label(latest_listing),
                    "sort_key": latest_listing.created_at,
                }
            )

        if latest_payment is not None:
            payment_status = FarmerService._status_label(latest_payment.status)
            notifications.append(
                {
                    "id": f"payment-{latest_payment.id}",
                    "title": "Payment update",
                    "copy": f"Your latest payment via {latest_payment.get_provider_display()} is {payment_status.lower()}.",
                    "time": FarmerService._relative_time(latest_payment.created_at),
                }
            )
            activity_items.append(
                {
                    "id": f"payment-{latest_payment.id}",
                    "type": "Payment",
                    "reference": latest_payment.description
                    or latest_payment.provider_reference
                    or latest_payment.get_provider_display(),
                    "date": FarmerService._format_date(latest_payment.created_at),
                    "status": payment_status,
                    "amount": FarmerService._format_amount(
                        latest_payment.amount, latest_payment.currency
                    ),
                    "sort_key": latest_payment.created_at,
                }
            )

        activity_items.sort(key=lambda item: item["sort_key"], reverse=True)
        activity = [
            {key: value for key, value in item.items() if key != "sort_key"}
            for item in activity_items[:5]
        ]

        analytics_service = getattr(
            import_module("apps.analytics.services"), "FarmerCreditScoringService"
        )
        score_payload = analytics_service.as_dashboard_payload(farmer)

        payment_provider_label = (
            latest_payment.get_provider_display()
            if latest_payment is not None
            else "No Payment Yet"
        )
        wallet_provider_key = FarmerService._wallet_provider_key(latest_payment)
        if wallet_provider_key == "bank":
            wallet_number = farmer.bank_account_number or "—"
        else:
            wallet_number = farmer.mobile_money_number or farmer.phone_number or "—"

        session_payload = {
            "identifier": farmer.nrc_number,
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "phone_number": user.phone_number,
                "role": user.role,
                "is_active": user.is_active,
            },
            "farmer": {
                "id": str(farmer.id),
                "firstName": farmer.first_name,
                "fullName": farmer.full_name,
                "nrc": farmer.nrc_number,
                "farmerId": farmer.farmer_id_display or str(farmer.id),
                "camp": farmer.camp_extension or "—",
                "campId": str(farmer.camp_id or ""),
                "district": farmer.district or "—",
                "districtId": str(
                    getattr(getattr(farmer, "camp", None), "district_id", None)
                    or farmer.district_ref_id
                    or ""
                ),
                "province": farmer.province or "—",
                "provinceId": str(
                    getattr(
                        getattr(getattr(farmer, "camp", None), "district", None),
                        "province_id",
                        None,
                    )
                    or getattr(
                        getattr(farmer, "district_ref", None), "province_id", None
                    )
                    or ""
                ),
                "verifiedLabel": "Verified Farmer"
                if farmer.is_verified
                else "Pending Verification",
                "avatarInitials": FarmerService._avatar_initials(farmer),
                "primaryCrop": farmer.primary_crop or "Maize",
                "qrIdCard": FarmerService.generate_farmer_qr_token(farmer),
                "cooperativeName": farmer.cooperative_name or "",
                "cooperativeRegistrationNumber": farmer.cooperative_registration_number
                or "",
            },
            "kyc": {
                "status": "approved" if farmer.is_verified else "required",
                "submittedAt": farmer.verified_at.isoformat()
                if farmer.verified_at
                else None,
            },
            "dashboard": {
                "listings": {
                    "activeCount": active_listing_count,
                    "openInquiryCount": open_inquiry_count,
                    "latest": {
                        "id": str(latest_listing.id),
                        "reference": latest_listing.reference_code,
                        "produce": latest_listing.produce_name,
                        "quantity": FarmerService._listing_quantity_label(latest_listing),
                        "price": FarmerService._format_amount(latest_listing.price_zmw),
                        "status": FarmerService._status_label(latest_listing.status),
                        "dateLabel": FarmerService._format_date(latest_listing.created_at),
                    }
                    if latest_listing is not None
                    else None,
                },
                "latestPayment": {
                    "amountLabel": FarmerService._format_amount(
                        latest_payment.amount, latest_payment.currency
                    )
                    if latest_payment is not None
                    else FarmerService._format_amount(0),
                    "provider": payment_provider_label,
                    "walletProviderKey": wallet_provider_key,
                    "walletNumber": wallet_number,
                    "walletExpiry": str(
                        (latest_payment.metadata or {}).get("wallet_expiry", "—")
                    )
                    if latest_payment is not None
                    else "—",
                    "status": FarmerService._status_label(latest_payment.status)
                    if latest_payment is not None
                    else "Pending",
                    "dateLabel": FarmerService._format_date(latest_payment.created_at)
                    if latest_payment is not None
                    else "—",
                },
                "score": score_payload,
                "market": FarmerService._build_market_snapshot(farmer),
                "notifications": notifications[:3],
                "activity": activity,
                "unread_notification_count": unread_notification_count,
            },
        }

        return session_payload

    @staticmethod
    def build_profile_payload(user) -> dict:
        session_payload = FarmerService.build_portal_session(user)
        farmer = FarmerService._latest_farmer_profile(user)

        return {
            "farmer": session_payload["farmer"],
            "kyc": session_payload["kyc"],
            "account": {
                "memberSince": FarmerService._format_date(farmer.created_at),
                "verificationDate": FarmerService._format_date(farmer.verified_at),
                "walletProvider": session_payload["dashboard"]["latestPayment"][
                    "provider"
                ],
                "activeListings": session_payload["dashboard"]["listings"]["activeCount"],
            },
            "activity": {
                "score": session_payload["dashboard"]["score"],
                "latestSettlement": {
                    "amountLabel": session_payload["dashboard"]["latestPayment"][
                        "amountLabel"
                    ],
                    "dateLabel": session_payload["dashboard"]["latestPayment"][
                        "dateLabel"
                    ],
                },
            },
        }

    @staticmethod
    @transaction.atomic
    def update_profile_payload(user, updates: dict) -> dict:
        farmer = FarmerService._latest_farmer_profile(user)
        update_fields = set()

        def _normalized_text(value, *, field_label: str, max_length: int) -> str:
            normalized = str(value or "").strip()
            if len(normalized) > max_length:
                raise ValueError(f"{field_label} must be at most {max_length} characters.")
            return normalized

        if "district_id" in updates:
            district_id = updates.get("district_id")
            if isinstance(district_id, dict):
                district_id = district_id.get("id")
            if district_id is not None:
                district_id = str(district_id).strip()

            if district_id:
                try:
                    district = District.objects.select_related("province").filter(pk=district_id).first()
                except Exception as exc:
                    raise ValueError("Selected district does not exist.") from exc
                if district is None:
                    raise ValueError("Selected district does not exist.")

                farmer.camp = None
                farmer.camp_extension = ""
                farmer.district_ref = district
                farmer.district_text = district.name
                farmer.province = district.province.name
                update_fields.update(
                    {
                        "camp",
                        "camp_extension",
                        "district_ref",
                        "district_text",
                        "province",
                    }
                )
            else:
                farmer.camp = None
                farmer.camp_extension = ""
                farmer.district_ref = None
                update_fields.update({"camp", "camp_extension", "district_ref"})

        if "fullName" in updates:
            normalized_name = " ".join(str(updates.get("fullName") or "").split())
            if not normalized_name:
                raise ValueError("Full name is required.")

            name_parts = normalized_name.split(" ", 1)
            farmer.first_name = name_parts[0]
            farmer.last_name = name_parts[1] if len(name_parts) > 1 else ""
            update_fields.update({"first_name", "last_name"})

            linked_user = farmer.user if farmer.user_id else None
            if linked_user is not None and hasattr(linked_user, "full_name"):
                linked_user.full_name = normalized_name
                linked_user.save(update_fields=["full_name"])

        if "nrc" in updates:
            normalized_nrc = FarmerService._validate_nrc(str(updates.get("nrc") or ""))
            duplicate_nrc_exists = (
                Farmer.all_objects
                .filter(nrc_number=normalized_nrc, is_deleted=False)
                .exclude(pk=farmer.pk)
                .exists()
            )
            if duplicate_nrc_exists:
                raise ValueError("Another active farmer already uses this NRC.")
            farmer.nrc_number = normalized_nrc
            update_fields.add("nrc_number")

        field_map = {
            "primaryCrop": "primary_crop",
            "province": "province",
            "district": "district_text",
            "camp": "camp_extension",
            "mobileMoneyNumber": "mobile_money_number",
            "bankName": "bank_name",
            "bankAccountNumber": "bank_account_number",
        }

        for payload_key, model_field in field_map.items():
            if payload_key in updates:
                if payload_key == "mobileMoneyNumber":
                    normalized_value = _normalized_text(
                        updates.get(payload_key),
                        field_label="Mobile money number",
                        max_length=15,
                    )
                elif payload_key == "bankName":
                    normalized_value = _normalized_text(
                        updates.get(payload_key),
                        field_label="Bank name",
                        max_length=100,
                    )
                elif payload_key == "bankAccountNumber":
                    normalized_value = _normalized_text(
                        updates.get(payload_key),
                        field_label="Bank account number",
                        max_length=30,
                    )
                else:
                    normalized_value = str(updates.get(payload_key) or "").strip()

                setattr(farmer, model_field, normalized_value)
                update_fields.add(model_field)

        if {"province", "district", "camp"} & set(updates.keys()):
            farmer.camp = None
            farmer.district_ref = None
            update_fields.update({"camp", "district_ref"})

        if update_fields:
            update_fields.add("updated_at")
            try:
                farmer.save(update_fields=sorted(update_fields))
            except IntegrityError as exc:
                message = str(exc).lower()
                if "unique_active_nrc" in message or "nrc" in message:
                    raise ValueError("Another active farmer already uses this NRC.") from exc
                raise ValueError("Profile update violates data constraints.") from exc
            except DataError as exc:
                raise ValueError("One or more profile fields are too long.") from exc

        return FarmerService.build_profile_payload(user)

    @staticmethod
    def build_payments_payload(user) -> dict:
        farmer = FarmerService._latest_farmer_profile(user)
        payments = list(farmer.payments.order_by("-created_at"))
        latest_payment = payments[0] if payments else None
        blockchain_model = getattr(import_module("apps.blockchain.models"), "BlockchainBlock")
        block_by_payment_id = {
            str(block.payment_id): block
            for block in blockchain_model.objects.filter(
                payment_id__in=[payment.id for payment in payments]
            )
        }

        completed_payments = [
            payment for payment in payments if payment.status == "COMPLETED"
        ]
        pending_payments = [
            payment
            for payment in payments
            if payment.status in {"PENDING", "PROCESSING"}
        ]

        total_earnings = sum(
            (Decimal(payment.amount) for payment in completed_payments), Decimal("0")
        )
        pending_total = sum(
            (Decimal(payment.amount) for payment in pending_payments), Decimal("0")
        )

        history = []
        for payment in payments:
            block = block_by_payment_id.get(str(payment.id))
            amount_prefix = "+" if payment.status == "COMPLETED" else ""
            provider_reference = payment.provider_reference or payment.idempotency_key
            history.append(
                {
                    "id": str(payment.id),
                    "date": FarmerService._format_date(payment.created_at),
                    "created_at": payment.created_at.isoformat(),
                    "updated_at": payment.updated_at.isoformat(),
                    "type": payment.description
                    or f"{payment.get_provider_display()} Settlement",
                    "ref": provider_reference,
                    "reference": provider_reference,
                    "provider": payment.get_provider_display(),
                    "provider_code": payment.provider,
                    "amount_zmw": float(payment.amount),
                    "currency": payment.currency,
                    "amount": f"{amount_prefix} {FarmerService._format_amount(payment.amount, payment.currency)}",
                    "status_code": payment.status,
                    "status": FarmerService._status_label(payment.status),
                    "statusClass": "status--success"
                    if payment.status == "COMPLETED"
                    else "status--neutral",
                    "typeClass": "income"
                    if payment.status == "COMPLETED"
                    else "expense",
                    "icon": "pi-wallet"
                    if payment.status == "COMPLETED"
                    else "pi-clock",
                    "chain_block_index": getattr(block, "index", None),
                    "block_hash": getattr(block, "block_hash", "") or "",
                    "polygon_tx_hash": getattr(block, "polygon_tx_hash", "") or "",
                }
            )

        return {
            "summary": {
                "totalEarnings": FarmerService._format_amount(total_earnings),
                "pendingSettlements": FarmerService._format_amount(pending_total),
                "pendingCount": len(pending_payments),
                "lastSettlement": FarmerService._format_amount(
                    latest_payment.amount, latest_payment.currency
                )
                if latest_payment is not None
                else FarmerService._format_amount(0),
                "lastSettlementDate": FarmerService._format_date(
                    latest_payment.created_at
                )
                if latest_payment is not None
                else "—",
                "walletBalance": FarmerService._format_amount(
                    latest_payment.amount, latest_payment.currency
                )
                if latest_payment is not None
                else FarmerService._format_amount(0),
            },
            "latestPayment": FarmerService.build_portal_session(user)["dashboard"][
                "latestPayment"
            ],
            "history": history,
        }

    @staticmethod
    def build_market_prices_payload(user) -> dict:
        from apps.market_prices.zamace import spot_cards

        farmer = FarmerService._latest_farmer_profile(user)
        market_price_model = getattr(
            import_module("apps.market_prices.models"), "MarketPrice"
        )

        queryset = market_price_model.objects.all()
        if farmer.province:
            province_queryset = queryset.filter(province__iexact=farmer.province)
            if province_queryset.exists():
                queryset = province_queryset

        commodity_names = list(queryset.values_list("commodity", flat=True).distinct())
        if farmer.primary_crop and farmer.primary_crop not in commodity_names:
            commodity_names.insert(0, farmer.primary_crop)
        if not commodity_names:
            commodity_names = [farmer.primary_crop or "Maize"]

        crop_cards = []
        for commodity in commodity_names[:6]:
            normalized_commodity = FarmerService._normalize_commodity(commodity)
            prices = list(
                queryset.filter(commodity=normalized_commodity).order_by(
                    "-recorded_at"
                )[:7]
            )
            if not prices:
                prices = list(
                    queryset.filter(commodity__iexact=commodity).order_by(
                        "-recorded_at"
                    )[:7]
                )
            prices.reverse()
            crop_cards.append(FarmerService._market_card_payload(commodity, prices))

        featured = next(
            (item for item in crop_cards if item["premiumRatio"] >= 0.15), None
        )
        top_gainer = max(
            crop_cards, key=lambda item: item["premiumRatio"], default=None
        )
        average_open_market = (
            sum((item["openMarketValue"] for item in crop_cards), 0) / len(crop_cards)
            if crop_cards
            else 0
        )
        alert_count = sum(1 for item in crop_cards if item["premiumRatio"] >= 0.15)

        return {
            "summary": {
                "marketOutlook": "Watchlist" if alert_count > 0 else "Stable",
                "marketOutlookTrend": f"{alert_count} alert{'s' if alert_count != 1 else ''}"
                if alert_count > 0
                else "Normal spread",
                "topGainer": top_gainer["name"]
                if top_gainer
                else (farmer.primary_crop or "Maize"),
                "topGainerTrend": top_gainer["premiumLabel"] if top_gainer else "0.0%",
                "volatility": "Elevated" if alert_count > 1 else "Low",
                "volatilityTrend": "Review sales timing"
                if alert_count > 1
                else "Stable",
                "regionalAverage": FarmerService._format_amount(average_open_market),
            },
            "featuredPriceAlert": featured,
            "crops": crop_cards,
            "exchange_prices": spot_cards(),
            "results": crop_cards,
            "selectedCrop": (
                farmer.primary_crop
                or (crop_cards[0]["name"] if crop_cards else "Maize")
            ).title(),
        }

    @staticmethod
    def fetch_dao_details(farmer_id: UUID | str) -> dict:
        """
        Pull farmer details from the DAO via ZIAMIS API for BEO review.

        Calls GET {ZIAMIS_BASE_URL}/farmers/{nrc_number}/dao-details.
        Maps the response but does NOT auto-update the farmer profile.
        BEO must explicitly call PATCH /farmers/{id}/ after reviewing.

        Returns the raw DAO record for BEO review.
        Raises ZIAMISConnectionError on network / config errors.
        Raises ZIAMISValidationError on invalid ZIAMIS response.
        """
        import requests
        from apps.core.exceptions import ZIAMISConnectionError, ZIAMISValidationError

        farmer = FarmerService.get_farmer(farmer_id)

        base_url = getattr(settings, "ZIAMIS_BASE_URL", "")
        api_key = getattr(settings, "ZIAMIS_API_KEY", "")

        if not base_url or not api_key:
            raise ZIAMISConnectionError(
                "ZIAMIS_BASE_URL or ZIAMIS_API_KEY not configured."
            )

        url = f"{base_url.rstrip('/')}/farmers/{farmer.nrc_number}/dao-details"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.get(url, headers=headers, timeout=30)
        except requests.RequestException as exc:
            raise ZIAMISConnectionError(f"Failed to connect to ZIAMIS: {exc}") from exc

        if response.status_code != 200:
            error_detail = (
                response.text[:200] if response.text else f"HTTP {response.status_code}"
            )
            raise ZIAMISConnectionError(
                f"ZIAMIS returned {response.status_code}: {error_detail}"
            )

        try:
            dao_record = response.json()
        except ValueError as exc:
            raise ZIAMISValidationError(
                "ZIAMIS returned invalid JSON response."
            ) from exc

        return {
            "farmer_id": str(farmer.id),
            "nrc_number": farmer.nrc_number,
            "source": "DAO",
            "dao_record": dao_record,
        }
