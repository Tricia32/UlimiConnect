"""Authentication services for OTP, JWT tokens, and user authentication."""
from importlib import import_module
import logging
import re
import secrets
import string
import sys
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.utils import timezone
from auditlog.models import LogEntry
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from utils.audit import log_audit_event

User = get_user_model()
logger = logging.getLogger(__name__)


def _offline_code_model():
    """Lazy import to avoid circular dependencies."""
    from .models import OfflineCode
    return OfflineCode


ROLE_HIERARCHY = {
    "driver": 1,
    "system_admin": 100,
    "moderator": 7,
    "camp_extension_officer": 4,
    "farmer_cooperative_leader": 2,
    "buyer": 1,
    "farmer": 1,
}

CREATABLE_ROLES = {
    "system_admin": [
        "driver",
        "buyer",
        "camp_extension_officer",
        "farmer",
        "farmer_cooperative_leader",
        "moderator",
        "system_admin",
    ],
    # Moderators are district-scoped: they manage field staff in their own district.
    "moderator": [
        "camp_extension_officer",
        "farmer_cooperative_leader",
    ],
}

ROLES_REQUIRING_CAMP = {"camp_extension_officer"}
ROLES_REQUIRING_DISTRICT = {
    "moderator",
    "farmer_cooperative_leader",
}


def normalize_phone_number(value: str) -> str:
    normalized = re.sub(r"[\s-]+", "", str(value or "").strip())
    if normalized.startswith("+2600") and len(normalized) == 14:
        return f"+260{normalized[5:]}"
    if normalized.startswith("2600") and len(normalized) == 13:
        return f"+260{normalized[4:]}"
    if normalized.startswith("0"):
        return f"+260{normalized[1:]}"
    if normalized.startswith("260"):
        return f"+{normalized}"
    return normalized


NRC_IDENTIFIER_RE = re.compile(r"^\d{6}/\d{2}/\d$")


def normalize_nrc_number(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def normalize_identifier(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if "@" in raw:
        return raw.lower()
    normalized_nrc = normalize_nrc_number(raw)
    if is_nrc_identifier(normalized_nrc):
        return normalized_nrc
    return normalize_phone_number(raw)


def is_phone_identifier(value: str) -> bool:
    normalized = normalize_identifier(value)
    return normalized.startswith("+") and normalized[1:].isdigit()


def is_nrc_identifier(value: str) -> bool:
    return bool(NRC_IDENTIFIER_RE.fullmatch(normalize_nrc_number(value)))


class OTPInvalidError(Exception):
    pass


class OTPExpiredError(Exception):
    pass


class OTPMaxAttemptsError(Exception):
    pass


class AccountLockedError(Exception):
    def __init__(self, locked_until):
        super().__init__("Account is locked")
        self.locked_until = locked_until


class OTPService:
    OTP_TTL_SECONDS = 600
    SIGNUP_SESSION_TTL_SECONDS = 3600
    PASSWORD_RESET_TOKEN_TTL_SECONDS = 900
    MAX_ATTEMPTS = 5
    ATTEMPTS_WINDOW_SECONDS = 900
    REQUEST_COOLDOWN_SECONDS = 10

    @staticmethod
    def _otp_key(phone_number: str) -> str:
        return f"auth:otp:{phone_number}"

    @staticmethod
    def _attempts_key(phone_number: str) -> str:
        return f"auth:otp_attempts:{phone_number}"

    @staticmethod
    def _last_sent_key(phone_number: str) -> str:
        return f"auth:otp_last_sent:{phone_number}"

    @staticmethod
    def _signup_verified_key(phone_number: str) -> str:
        return f"auth:signup_verified:{phone_number}"

    @staticmethod
    def _signup_password_key(phone_number: str) -> str:
        return f"auth:signup_password:{phone_number}"

    @staticmethod
    def _is_test_runner() -> bool:
        return "pytest" in sys.modules or any(arg == "test" for arg in sys.argv)

    @staticmethod
    def _allow_any_otp() -> bool:
        if OTPService._is_test_runner():
            return False
        return bool(getattr(settings, "ALLOW_ANY_OTP_IN_DEBUG", False))

    @staticmethod
    def _matches_db_or_default_otp(phone_number: str, otp: str) -> bool:
        """Check active OTPToken rows in PostgreSQL (and DEFAULT_OTP_CODE fallback)."""
        from .models import OTPToken

        code = str(otp or "").strip()
        if len(code) != 6 or not code.isdigit():
            return False

        now = timezone.now()
        db_token = (
            OTPToken.objects.filter(
                user__phone_number=phone_number,
                code=code,
                is_used=False,
                expires_at__gt=now,
            )
            .order_by("-expires_at")
            .first()
        )
        if db_token is not None:
            # Keep permanent default tokens (year >= 2099) reusable across logins.
            if db_token.expires_at.year < 2099:
                db_token.is_used = True
                db_token.save(update_fields=["is_used"])
            return True

        if not OTPService._is_test_runner():
            default_code = str(getattr(settings, "DEFAULT_OTP_CODE", "") or "").strip()
            if default_code and code == default_code:
                return True
        return False

    @staticmethod
    def _signup_verified_ttl_seconds() -> int:
        if OTPService._allow_any_otp():
            return 24 * 60 * 60
        return OTPService.SIGNUP_SESSION_TTL_SECONDS

    @staticmethod
    def generate_otp(phone_number: str) -> str:
        existing = cache.get(OTPService._otp_key(phone_number))
        if existing and cache.get(OTPService._last_sent_key(phone_number)):
            cache.set(OTPService._otp_key(phone_number), str(existing), timeout=OTPService.OTP_TTL_SECONDS)
            return str(existing)

        otp = f"{secrets.randbelow(10**6):06d}"
        cache.set(OTPService._otp_key(phone_number), otp, timeout=OTPService.OTP_TTL_SECONDS)
        cache.set(OTPService._last_sent_key(phone_number), timezone.now().isoformat(), timeout=OTPService.REQUEST_COOLDOWN_SECONDS)
        if settings.DEBUG:
            logger.info("OTP for %s: %s", phone_number, otp)
        return otp

    @staticmethod
    def _get_attempts(phone_number: str) -> int:
        return int(cache.get(OTPService._attempts_key(phone_number), 0))

    @staticmethod
    def _increment_attempts(phone_number: str) -> None:
        attempts_key = OTPService._attempts_key(phone_number)
        attempts = OTPService._get_attempts(phone_number) + 1
        cache.set(attempts_key, attempts, timeout=OTPService.ATTEMPTS_WINDOW_SECONDS)

    @staticmethod
    def verify_otp(phone_number: str, otp: str) -> bool:
        if OTPService._allow_any_otp() or OTPService._matches_db_or_default_otp(phone_number, otp):
            cache.delete(OTPService._otp_key(phone_number))
            cache.delete(OTPService._attempts_key(phone_number))
            return True

        if OTPService._get_attempts(phone_number) >= OTPService.MAX_ATTEMPTS:
            raise OTPMaxAttemptsError("Maximum OTP verification attempts exceeded")

        stored_otp = cache.get(OTPService._otp_key(phone_number))
        if stored_otp is None:
            raise OTPExpiredError("OTP has expired")

        if otp != stored_otp:
            OTPService._increment_attempts(phone_number)
            raise OTPInvalidError("Invalid OTP")

        cache.delete(OTPService._otp_key(phone_number))
        cache.delete(OTPService._attempts_key(phone_number))
        return True

    @staticmethod
    def mark_signup_phone_verified(phone_number: str) -> None:
        cache.set(
            OTPService._signup_verified_key(phone_number),
            True,
            timeout=OTPService._signup_verified_ttl_seconds(),
        )

    @staticmethod
    def is_signup_phone_verified(phone_number: str) -> bool:
        if OTPService._allow_any_otp():
            return True
        return bool(cache.get(OTPService._signup_verified_key(phone_number)))

    @staticmethod
    def clear_signup_phone_verified(phone_number: str) -> None:
        cache.delete(OTPService._signup_verified_key(phone_number))

    @staticmethod
    def cache_signup_password(phone_number: str, password: str) -> None:
        cache.set(
            OTPService._signup_password_key(phone_number),
            str(password or ""),
            timeout=OTPService._signup_verified_ttl_seconds(),
        )

    @staticmethod
    def get_signup_password(phone_number: str) -> str | None:
        password = cache.get(OTPService._signup_password_key(phone_number))
        if password is None:
            return None
        return str(password)

    @staticmethod
    def clear_signup_password(phone_number: str) -> None:
        cache.delete(OTPService._signup_password_key(phone_number))

    @staticmethod
    def clear_signup_session(phone_number: str) -> None:
        OTPService.clear_signup_phone_verified(phone_number)
        OTPService.clear_signup_password(phone_number)

    # ── Password reset OTP (separate cache keys from login OTP) ──────────

    @staticmethod
    def _pwreset_otp_key(phone_number: str) -> str:
        return f"auth:pwreset_otp:{phone_number}"

    @staticmethod
    def _pwreset_attempts_key(phone_number: str) -> str:
        return f"auth:pwreset_otp_attempts:{phone_number}"

    @staticmethod
    def _pwreset_last_sent_key(phone_number: str) -> str:
        return f"auth:pwreset_otp_last_sent:{phone_number}"

    @staticmethod
    def generate_password_reset_otp(phone_number: str) -> str:
        existing = cache.get(OTPService._pwreset_otp_key(phone_number))
        if existing and cache.get(OTPService._pwreset_last_sent_key(phone_number)):
            cache.set(OTPService._pwreset_otp_key(phone_number), str(existing), timeout=OTPService.OTP_TTL_SECONDS)
            return str(existing)

        otp = f"{secrets.randbelow(10**6):06d}"
        cache.set(OTPService._pwreset_otp_key(phone_number), otp, timeout=OTPService.OTP_TTL_SECONDS)
        cache.set(
            OTPService._pwreset_last_sent_key(phone_number),
            timezone.now().isoformat(),
            timeout=OTPService.REQUEST_COOLDOWN_SECONDS,
        )
        return otp

    @staticmethod
    def _get_pwreset_attempts(phone_number: str) -> int:
        return int(cache.get(OTPService._pwreset_attempts_key(phone_number), 0))

    @staticmethod
    def _increment_pwreset_attempts(phone_number: str) -> None:
        attempts_key = OTPService._pwreset_attempts_key(phone_number)
        attempts = OTPService._get_pwreset_attempts(phone_number) + 1
        cache.set(attempts_key, attempts, timeout=OTPService.ATTEMPTS_WINDOW_SECONDS)

    @staticmethod
    def verify_password_reset_otp(phone_number: str, otp: str) -> bool:
        if OTPService._allow_any_otp() or OTPService._matches_db_or_default_otp(phone_number, otp):
            cache.delete(OTPService._pwreset_otp_key(phone_number))
            cache.delete(OTPService._pwreset_attempts_key(phone_number))
            return True

        if OTPService._get_pwreset_attempts(phone_number) >= OTPService.MAX_ATTEMPTS:
            raise OTPMaxAttemptsError("Maximum OTP verification attempts exceeded")

        stored_otp = cache.get(OTPService._pwreset_otp_key(phone_number))
        if stored_otp is None:
            raise OTPExpiredError("OTP has expired")

        if otp != stored_otp:
            OTPService._increment_pwreset_attempts(phone_number)
            raise OTPInvalidError("Invalid OTP")

        cache.delete(OTPService._pwreset_otp_key(phone_number))
        cache.delete(OTPService._pwreset_attempts_key(phone_number))
        return True

    @staticmethod
    def _pwreset_token_key(reset_token: str) -> str:
        return f"auth:pwreset_token:{reset_token}"

    @staticmethod
    def generate_password_reset_token(*, phone_number: str, identifier: str) -> str:
        reset_token = secrets.token_urlsafe(32)
        cache.set(
            OTPService._pwreset_token_key(reset_token),
            {
                "phone_number": phone_number,
                "identifier": identifier,
            },
            timeout=OTPService.PASSWORD_RESET_TOKEN_TTL_SECONDS,
        )
        return reset_token

    @staticmethod
    def consume_password_reset_token(reset_token: str):
        token_key = OTPService._pwreset_token_key(reset_token)
        token_data = cache.get(token_key)
        if not token_data:
            return None
        cache.delete(token_key)
        return token_data


class TokenService:
    @staticmethod
    def _base_claims(user) -> dict:
        return {
            "role": user.role,
            "full_name": user.full_name,
            "phone_number": user.phone_number,
            "province": getattr(user, "province", ""),
            "district": getattr(user, "district", ""),
            "camp_extension": getattr(user, "camp_extension", ""),
            "district_id": str(getattr(user, "district_id", "") or ""),
            "camp_id": str(getattr(user, "camp_id", "") or ""),
            "must_change_password": bool(getattr(user, "must_change_password", False)),
        }

    @staticmethod
    def _optional_farmer_claims(user) -> dict:
        if user.role != "farmer":
            return {}

        farmer_profile = getattr(user, "farmer_profile", None)
        return {"farmer_id": str(farmer_profile.id) if farmer_profile else None}

    @staticmethod
    def get_tokens_for_user(user) -> dict:
        refresh = RefreshToken.for_user(user)
        access = refresh.access_token

        claims = {
            **TokenService._base_claims(user),
            **TokenService._optional_farmer_claims(user),
        }
        for key, value in claims.items():
            access[key] = value
            refresh[key] = value

        return {
            "access": str(access),
            "refresh": str(refresh),
        }

    @staticmethod
    def blacklist_refresh(refresh_token_str: str) -> bool:
        try:
            untyped = UntypedToken(refresh_token_str)
            if untyped.payload.get("token_type") != "refresh":
                raise ValueError("Refresh token is required")
            token = RefreshToken(refresh_token_str)
            token.blacklist()
            return True
        except (TokenError, ValueError) as exc:
            logger.warning("Failed to blacklist refresh token: %s", exc)
            raise ValueError("Invalid refresh token") from exc
        except Exception as exc:
            logger.warning("Failed to blacklist refresh token")
            raise ValueError("Invalid refresh token") from exc

    @staticmethod
    def blacklist_user_tokens(user) -> int:
        blacklisted = 0
        for token in OutstandingToken.objects.filter(user=user):
            _, created = BlacklistedToken.objects.get_or_create(token=token)
            if created:
                blacklisted += 1
        return blacklisted


class UserService:
    MAX_FAILED_ATTEMPTS = 5
    LOCK_DURATION_MINUTES = 30

    @staticmethod
    def get_by_phone(phone_number: str):
        try:
            return User.objects.get(phone_number=phone_number)
        except User.DoesNotExist:
            return None

    @staticmethod
    def _get_farmer_user_by_nrc(nrc_number: str):
        """Resolve farmer user by NRC without loading GIS columns on Farmer.

        Loading full Farmer rows (including PointField) on a non-PostGIS / non-SpatiaLite
        dev DB causes AttributeError on DatabaseOperations. values_list only selects
        `user_id`, avoiding that path.
        """
        farmers_models = import_module("apps.farmers.models")
        user_id = (
            farmers_models.Farmer.objects.filter(nrc_number=nrc_number, is_deleted=False)
            .values_list("user_id", flat=True)
            .first()
        )
        if user_id is None:
            return None
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None

    @staticmethod
    def _get_user_by_phone(phone_number: str):
        try:
            user = User.objects.get(phone_number=phone_number)
        except User.DoesNotExist:
            return None
        if user.role == "farmer":
            farmers_models = import_module("apps.farmers.models")
            if not farmers_models.Farmer.objects.filter(user_id=user.id, is_deleted=False).exists():
                return None
        return user

    @staticmethod
    def _get_staff_user_by_email(email: str):
        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            return None
        if user.role == "farmer":
            return None
        return user

    @staticmethod
    def get_by_identifier(identifier: str):
        normalized = normalize_identifier(identifier)
        if is_nrc_identifier(normalized):
            return UserService._get_farmer_user_by_nrc(normalized)
        if is_phone_identifier(normalized):
            return UserService._get_user_by_phone(normalized)
        return UserService._get_staff_user_by_email(normalized)

    @staticmethod
    def _reset_failed_login_state(user) -> None:
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_attempts", "locked_until"])

    @staticmethod
    def _register_failed_login(user, now) -> None:
        user.failed_login_attempts += 1
        update_fields = ["failed_login_attempts"]
        if user.failed_login_attempts >= UserService.MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=UserService.LOCK_DURATION_MINUTES)
            update_fields.append("locked_until")
        user.save(update_fields=update_fields)

    @staticmethod
    def authenticate_user(identifier: str, password: str):
        user = UserService.get_by_identifier(identifier)
        if user is None:
            return None

        if not user.is_active:
            return None

        now = timezone.now()
        if user.locked_until and user.locked_until > now:
            raise AccountLockedError(user.locked_until)

        if user.check_password(password):
            UserService._reset_failed_login_state(user)
            return user

        UserService._register_failed_login(user, now)
        return None

    @staticmethod
    def authenticate_otp_user(identifier: str):
        user = UserService.get_by_identifier(identifier)
        if user is None or not user.is_active:
            return None

        now = timezone.now()
        if user.locked_until and user.locked_until > now:
            raise AccountLockedError(user.locked_until)

        UserService._reset_failed_login_state(user)
        return user

    @staticmethod
    def update_last_login(user, ip_address: str | None = None):
        user.last_login = timezone.now()
        update_fields = ["last_login"]
        if ip_address:
            user.last_login_ip = ip_address
            update_fields.append("last_login_ip")
        user.save(update_fields=update_fields)

    @staticmethod
    @transaction.atomic
    def register_farmer_signup(data: dict):
        from django.db import DataError, IntegrityError

        phone_number = normalize_phone_number(data["phone_number"])
        email = (data.get("email") or "").strip() or None
        password = data["password"]

        if User.objects.filter(phone_number=phone_number).exists():
            raise ValueError("An account with this phone number already exists.")
        if email and User.objects.filter(email__iexact=email).exists():
            raise ValueError("An account with this email address already exists.")

        first_name = data["first_name"].strip()
        last_name = data["last_name"].strip()
        full_name = f"{first_name} {last_name}".strip()[:150]

        resolved_email = email
        if not resolved_email:
            candidate_email = f"{phone_number.strip('+')}@ulimiconnect.local"
            if User.objects.filter(email__iexact=candidate_email).exists():
                candidate_email = f"{phone_number.strip('+')}.{secrets.token_hex(3)}@ulimiconnect.local"
            resolved_email = candidate_email

        try:
            user = User.objects.create_user(
                email=resolved_email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                full_name=full_name,
                phone_number=phone_number,
                role="farmer",
                must_change_password=False,
            )
        except IntegrityError as exc:
            raise ValueError("An account with this phone number or email address already exists.") from exc
        except DataError as exc:
            raise ValueError("One or more registration fields exceed the maximum allowed length.") from exc

        farmer_services_module = import_module("apps.farmers.services")
        farmer_service = farmer_services_module.FarmerService

        farmer_payload = {
            "user": user,
            "first_name": first_name,
            "last_name": last_name,
            "gender": data["gender"],
            "date_of_birth": data.get("date_of_birth"),
            "nrc_number": data["nrc_number"],
            "phone_number": phone_number,
            "province_id": data.get("province_id"),
            "district_id": data.get("district_id"),
            "camp_id": data.get("camp_id"),
            "province": data["province"],
            "district": data["district"],
            "camp_extension": data["camp_extension"],
            "village": data.get("village", ""),
            "ward": data.get("ward", ""),
            "farming_type": data["farming_type"],
            "total_land_hectares": data["total_land_hectares"],
            "cultivated_hectares": data["cultivated_hectares"],
            "primary_crop": data["primary_crop"],
            "secondary_crops": data.get("secondary_crops", []),
            "mobile_money_number": data.get("mobile_money_number", ""),
            "bank_name": data.get("bank_name", ""),
            "bank_account_number": data.get("bank_account_number", ""),
            "nrc_front_image_key": data.get("nrc_front_image_key", ""),
            "nrc_back_image_key": data.get("nrc_back_image_key", ""),
        }
        if data.get("gps_lat") is not None and data.get("gps_lng") is not None:
            farmer_payload["gps_lat"] = data["gps_lat"]
            farmer_payload["gps_lng"] = data["gps_lng"]

        try:
            farmer = farmer_service.register_farmer(
                farmer_payload,
                registered_by=None,
            )
        except (
            farmer_services_module.DuplicateActiveFarmerError,
            farmer_services_module.FarmerRestorableError,
            farmer_services_module.InvalidNRCError,
        ) as exc:
            raise ValueError(str(exc)) from exc
        except IntegrityError as exc:
            raise ValueError("Active farmer with this NRC already exists.") from exc
        except DataError as exc:
            raise ValueError("Invalid farm or personal details submitted.") from exc

        biometric_verification = data.get("biometric_verification") or {}
        face_template = biometric_verification.get("face_template") or []
        if face_template:
            biometric_service = import_module("apps.farmers.biometric_service")
            farmer = biometric_service.enroll_farmer(farmer, face_template)

        # Move NRC images from temp keys to final farmer keys
        nrc_front_key = data.get("nrc_front_image_key", "").strip()
        nrc_back_key = data.get("nrc_back_image_key", "").strip()
        if nrc_front_key or nrc_back_key:
            farmer = farmer_service.finalize_nrc_photos(farmer, nrc_front_key, nrc_back_key)
        return user, farmer


class UserCreationService:
    DEFAULT_STAFF_PASSWORD = getattr(settings, "DEFAULT_STAFF_PASSWORD", "UlimiConnect@123")

    @staticmethod
    def get_creatable_role_options(creator_role: str) -> list[dict[str, str]]:
        """Value/label pairs for roles a user may create; labels come from User.ROLE_CHOICES (single source with CREATABLE_ROLES)."""
        from .models import ROLE_CHOICES

        label_map = dict(ROLE_CHOICES)
        roles = CREATABLE_ROLES.get(creator_role, [])
        out: list[dict[str, str]] = []
        for role in roles:
            label = label_map.get(role) or str(role).replace("_", " ").title()
            out.append({"value": role, "label": label})
        return out

    @staticmethod
    def flat_creatable_roles() -> set[str]:
        return {role for roles in CREATABLE_ROLES.values() for role in roles}

    @staticmethod
    def can_manage_role(creator_role: str, target_role: str) -> bool:
        allowed_roles = CREATABLE_ROLES.get(creator_role, [])
        return (
            target_role in allowed_roles
            and ROLE_HIERARCHY.get(target_role, 0) < ROLE_HIERARCHY.get(creator_role, 0)
        )

    @staticmethod
    def _location_models():
        farmers_models = import_module("apps.farmers.models")
        return farmers_models.District, farmers_models.Camp

    @staticmethod
    def resolve_location_scope(camp_id=None, district_id=None) -> dict:
        District, Camp = UserCreationService._location_models()

        district = None
        camp = None
        if camp_id:
            camp = Camp.objects.select_related("district", "district__province").filter(pk=camp_id).first()
            if camp is None:
                raise ValidationError({"camp_id": "Selected camp does not exist."})
            if district_id and str(camp.district_id) != str(district_id):
                raise ValidationError({"camp_id": "Selected camp does not belong to the selected district."})
            district_id = camp.district_id
            district = camp.district

        if district_id and district is None:
            district = District.objects.select_related("province").filter(pk=district_id).first()
            if district is None:
                raise ValidationError({"district_id": "Selected district does not exist."})

        province_name = getattr(getattr(district, "province", None), "name", "") if district else ""
        return {
            "district_id": getattr(district, "id", district_id),
            "camp_id": getattr(camp, "id", camp_id),
            "district_name": getattr(district, "name", ""),
            "camp_name": getattr(camp, "name", ""),
            "province_name": province_name,
        }

    @staticmethod
    def validate_required_locations(role: str, camp_id=None, district_id=None) -> None:
        if role in ROLES_REQUIRING_CAMP and not camp_id:
            raise ValidationError({"camp_id": "This role requires a camp assignment."})
        if role in ROLES_REQUIRING_DISTRICT and not district_id:
            raise ValidationError({"district_id": "This role requires a district assignment."})

    @staticmethod
    def _generate_temporary_password(length: int = 10) -> str:
        return str(UserCreationService.DEFAULT_STAFF_PASSWORD)

    @staticmethod
    def _send_welcome_email(target_user, temporary_password: str) -> bool:
        from apps.notifications.services import EmailService
        if not getattr(target_user, "email", None):
            return False

        full = (getattr(target_user, "full_name", None) or "").strip()
        greeting = full.split()[0] if full else "there"
        message = (
            f"Hello {greeting},\n\n"
            f"Your Ulimi Connect staff account has been created.\n"
            f"Your temporary password is: {temporary_password}\n"
            f"Please log in and change your password immediately."
        )
        try:
            EmailService.send(to_email=target_user.email, subject="Welcome to Ulimi Connect", body=message)
            return True
        except Exception as e:
            logger.error("Failed to send welcome email to %s: %s", target_user.id, e)
            return False

    @staticmethod
    def _audit_user_event(action_label: str, actor, target, metadata: dict, action: int) -> None:
        log_audit_event(action_label, actor_id=actor.id, target_user_id=target.id, **metadata)
        LogEntry.objects.log_create(
            target,
            force_log=True,
            action=action,
            actor=actor,
            actor_email=getattr(actor, "email", None),
            changes={action_label: metadata},
            additional_data=metadata,
        )

    @staticmethod
    def assert_management_permission(requesting_user, target_user) -> None:
        if requesting_user.pk == target_user.pk:
            raise PermissionError("You cannot manage your own account through this endpoint.")
        if not UserCreationService.can_manage_role(requesting_user.role, target_user.role):
            raise PermissionError(
                f"A {requesting_user.role} cannot manage a {target_user.role} account."
            )
        if requesting_user.role == "moderator":
            if not requesting_user.district_id:
                raise PermissionError("Your account is missing a district assignment.")
            if target_user.district_id != requesting_user.district_id:
                raise PermissionError("You can only manage users in your own district.")

    @staticmethod
    @transaction.atomic
    def create_staff_user(
        creator: User,
        full_name: str,
        email: str,
        phone_number: str,
        role: str,
        camp_id=None,
        district_id=None,
    ) -> tuple[User, str]:
        if not UserCreationService.can_manage_role(creator.role, role):
            raise PermissionError(f"A {creator.role} cannot create a {role} account.")

        if creator.role == "moderator":
            if not creator.district_id:
                raise PermissionError("Your account is missing a district assignment.")
            if district_id and str(district_id) != str(creator.district_id):
                raise PermissionError("You can only create users in your own district.")
            district_id = creator.district_id

        location_scope = UserCreationService.resolve_location_scope(camp_id=camp_id, district_id=district_id)
        district_id = location_scope["district_id"]
        camp_id = location_scope["camp_id"]
        if not (creator.role == "system_admin" and not camp_id and not district_id):
            UserCreationService.validate_required_locations(role, camp_id=camp_id, district_id=district_id)

        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"email": "Email already registered"})
        if User.objects.filter(phone_number=phone_number).exists():
            raise ValidationError({"phone_number": "Phone already registered"})

        temporary_password = UserCreationService._generate_temporary_password()
        user = User.objects.create_user(
            email=email,
            full_name=full_name,
            phone_number=phone_number,
            role=role,
            password=temporary_password,
            is_active=True,
            is_staff=True,
            must_change_password=True,
            camp_id=camp_id,
            district_id=district_id,
            created_by=creator,
            province=location_scope["province_name"],
            district=location_scope["district_name"],
            camp_extension=location_scope["camp_name"],
        )

        email_sent = UserCreationService._send_welcome_email(user, temporary_password)
        user._welcome_email_sent = email_sent

        UserCreationService._audit_user_event(
            "USER_CREATED",
            actor=creator,
            target=user,
            metadata={
                "role": role,
                "district": str(district_id) if district_id else None,
                "camp": str(camp_id) if camp_id else None,
                "created_at": timezone.now().isoformat(),
                "email_sent": email_sent,
                "password_delivery": "admin_display",
            },
            action=LogEntry.Action.CREATE,
        )
        return user, temporary_password

    @staticmethod
    @transaction.atomic
    def resend_welcome_email(target_user: User, requesting_user: User) -> str:
        UserCreationService.assert_management_permission(requesting_user, target_user)
        temporary_password = UserCreationService._generate_temporary_password()
        target_user.set_password(temporary_password)
        target_user.must_change_password = True
        target_user.save(update_fields=["password", "must_change_password"])
        email_sent = UserCreationService._send_welcome_email(target_user, temporary_password)
        UserCreationService._audit_user_event(
            "USER_WELCOME_EMAIL_RESENT",
            actor=requesting_user,
            target=target_user,
            metadata={
                "role": target_user.role,
                "district": str(target_user.district_id) if target_user.district_id else None,
                "camp": str(target_user.camp_id) if target_user.camp_id else None,
                "resent_at": timezone.now().isoformat(),
                "email_sent": email_sent,
                "password_delivery": "admin_display",
            },
            action=LogEntry.Action.UPDATE,
        )
        return temporary_password

    @staticmethod
    @transaction.atomic
    def deactivate_user(target_user: User, requesting_user: User, reason: str) -> None:
        UserCreationService.assert_management_permission(requesting_user, target_user)
        if not str(reason or "").strip():
            raise ValidationError({"reason": "A deactivation reason is required."})

        target_user.is_active = False
        target_user.deactivated_at = timezone.now()
        target_user.deactivation_reason = str(reason).strip()
        target_user.save(update_fields=["is_active", "deactivated_at", "deactivation_reason"])
        blacklisted = TokenService.blacklist_user_tokens(target_user)
        UserCreationService._audit_user_event(
            "USER_DEACTIVATED",
            actor=requesting_user,
            target=target_user,
            metadata={
                "reason": target_user.deactivation_reason,
                "deactivated_at": target_user.deactivated_at.isoformat() if target_user.deactivated_at else None,
                "blacklisted_tokens": blacklisted,
            },
            action=LogEntry.Action.UPDATE,
        )


# ── Offline MFA Code Service ──────────────────────────────────────

class OfflineCodeService:
    """Pre-generated offline MFA codes for farmer login without network access.

    Codes expire on first use AND after a fixed time window (default 30 days).
    """

    DEFAULT_COUNT = 10
    DEFAULT_EXPIRY_DAYS = 30
    CODE_LENGTH = 8
    CODE_CHARACTERS = string.ascii_uppercase + string.digits

    @staticmethod
    def _model():
        return _offline_code_model()

    @classmethod
    def _generate_code(cls) -> str:
        return "".join(secrets.choice(cls.CODE_CHARACTERS) for _ in range(cls.CODE_LENGTH))

    @classmethod
    def generate_codes(cls, user, count: int | None = None, expiry_days: int | None = None):
        """Generate a set of offline MFA codes for a farmer.

        Previous active (unused, non-expired) codes are invalidated first.
        Returns list of plaintext codes to display once.
        """
        count = count or cls.DEFAULT_COUNT
        expiry_days = expiry_days or cls.DEFAULT_EXPIRY_DAYS
        model = cls._model()
        now = timezone.now()
        expires_at = now + timedelta(days=expiry_days)

        model.objects.filter(user=user, is_used=False, expires_at__gt=now).update(
            is_used=True, used_at=now
        )

        codes = [
            model(user=user, code=cls._generate_code(), expires_at=expires_at)
            for _ in range(count)
        ]
        with transaction.atomic():
            model.objects.bulk_create(codes)

        logger.info("Generated %d offline codes for user %s", count, user.id)
        return list(model.objects.filter(
            user=user, is_used=False, expires_at__gt=now
        ).values_list("code", flat=True))

    @classmethod
    def verify_code(cls, user, code: str) -> bool:
        """Verify an offline code. On success, the code is marked as used."""
        model = cls._model()
        now = timezone.now()

        try:
            offline_code = model.objects.get(user=user, code=code.upper().strip())
        except model.DoesNotExist:
            return False

        if not offline_code.is_valid():
            return False

        offline_code.is_used = True
        offline_code.used_at = now
        offline_code.save(update_fields=["is_used", "used_at"])

        logger.info("Offline code verified for user %s", user.id)
        return True

    @classmethod
    def revoke_all(cls, user):
        """Revoke all active offline codes for a user."""
        model = cls._model()
        now = timezone.now()
        revoked = model.objects.filter(
            user=user, is_used=False, expires_at__gt=now
        ).update(is_used=True, used_at=now)
        logger.info("Revoked %d offline codes for user %s", revoked, user.id)
        return revoked
