"""
Serializers for authentication endpoints.
"""
import re
from zoneinfo import available_timezones

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.farmers.models import Farmer
from utils.field_validation import validate_otp_code
from .services import (
    CREATABLE_ROLES,
    ROLE_HIERARCHY,
    ROLES_REQUIRING_CAMP,
    ROLES_REQUIRING_DISTRICT,
    UserCreationService,
    normalize_identifier,
    normalize_nrc_number,
    normalize_phone_number,
)
from .models import UserDraft, UserPreference

User = get_user_model()

ZAMBIAN_PHONE_RE = re.compile(r"^\+?260[79][0-9]{8}$|^0[79][0-9]{8}$")


class GoogleIdTokenSerializer(serializers.Serializer):
    """Google Sign-In credential (JWT) from GIS client."""

    id_token = serializers.CharField(write_only=True, min_length=20)


class LoginSerializer(serializers.Serializer):
    """Accepts identifier + password, returns JWT tokens."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("email")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    """Request a password reset code (no password required)."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    account_type = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("phone_number")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)
        return attrs


class PasswordResetVerifySerializer(serializers.Serializer):
    """Verify a reset OTP and exchange it for a one-time reset token."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    otp = serializers.CharField(max_length=6, min_length=6)
    account_type = serializers.CharField(required=False, allow_blank=True)

    def validate_otp(self, value):
        return validate_otp_code(value)

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("phone_number")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)
        return attrs


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Confirm password reset with either a reset token or the legacy OTP-only flow."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    otp = serializers.CharField(max_length=6, min_length=6, required=False, allow_blank=True)
    reset_token = serializers.CharField(required=False, allow_blank=True)
    new_password = serializers.CharField(write_only=True, style={"input_type": "password"}, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"}, required=False, allow_blank=True)
    confirm_password = serializers.CharField(write_only=True, style={"input_type": "password"})
    account_type = serializers.CharField(required=False, allow_blank=True)

    def validate_otp(self, value):
        if not value:
            return value
        return validate_otp_code(value)

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("phone_number")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)

        new_password = attrs.get("new_password") or attrs.get("password") or ""
        confirm_password = attrs["confirm_password"]
        reset_token = attrs.get("reset_token") or ""
        otp = attrs.get("otp") or ""

        if not reset_token and not otp:
            raise serializers.ValidationError({"reset_token": "Reset token or OTP is required."})
        if not new_password:
            raise serializers.ValidationError({"password": "New password is required."})
        if new_password != confirm_password:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(new_password)
        attrs["new_password"] = new_password
        return attrs


class OTPRequestSerializer(serializers.Serializer):
    """Request an OTP after validating the user's credentials."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"}, required=False, allow_blank=True)

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("phone_number")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)
        return attrs


class OTPVerifySerializer(serializers.Serializer):
    """Verify the 6-digit OTP code."""

    identifier = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    otp = serializers.CharField(max_length=6, min_length=6)

    def validate_otp(self, value):
        return validate_otp_code(value)

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("phone_number")
        if not identifier:
            raise serializers.ValidationError({"identifier": "Email, phone number, or NRC is required."})
        attrs["identifier"] = normalize_identifier(identifier)
        return attrs


class SignupOTPRequestSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=15)
    password = serializers.CharField(write_only=True, style={"input_type": "password"}, required=False, allow_blank=True)
    confirm_password = serializers.CharField(write_only=True, style={"input_type": "password"}, required=False, allow_blank=True)

    def validate_phone_number(self, value):
        normalized = normalize_phone_number(value)
        stripped = normalized.strip()
        if not stripped.startswith("+") or not stripped[1:].isdigit() or not (10 <= len(stripped[1:]) <= 14):
            raise serializers.ValidationError("Phone number must be in international format, e.g. +26097XXXXXXX.")
        return stripped

    def validate(self, attrs):
        password = attrs.get("password") or ""
        confirm_password = attrs.get("confirm_password") or ""
        if not password and not confirm_password:
            return attrs
        if confirm_password and password != confirm_password:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(password)
        return attrs


class FarmerSignupSerializer(serializers.Serializer):
    """Public farmer self-registration payload after OTP verification."""

    PAYOUT_METHOD_CHOICES = (
        ("mobile_money", "Mobile Money"),
        ("bank_transfer", "Bank Transfer"),
    )

    phone_number = serializers.CharField(max_length=15)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    gender = serializers.ChoiceField(choices=Farmer.Gender.choices)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    nrc_number = serializers.CharField(max_length=20)
    province_id = serializers.UUIDField(required=False, allow_null=True)
    district_id = serializers.UUIDField(required=False, allow_null=True)
    camp_id = serializers.UUIDField(required=False, allow_null=True)
    province = serializers.CharField(max_length=50)
    district = serializers.CharField(max_length=80)
    camp_extension = serializers.CharField(max_length=100)
    village = serializers.CharField(max_length=100, required=False, allow_blank=True)
    ward = serializers.CharField(max_length=80, required=False, allow_blank=True)
    farming_type = serializers.ChoiceField(choices=Farmer.FarmingType.choices)
    total_land_hectares = serializers.DecimalField(max_digits=8, decimal_places=2)
    cultivated_hectares = serializers.DecimalField(max_digits=8, decimal_places=2)
    primary_crop = serializers.CharField(max_length=50)
    secondary_crops = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        allow_empty=True,
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    payout_method = serializers.ChoiceField(choices=PAYOUT_METHOD_CHOICES)
    mobile_money_number = serializers.CharField(max_length=15, required=False, allow_blank=True)
    bank_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    bank_account_number = serializers.CharField(max_length=30, required=False, allow_blank=True)
    nrc_front_image_key = serializers.CharField(max_length=255, required=False, allow_blank=True)
    nrc_back_image_key = serializers.CharField(max_length=255, required=False, allow_blank=True)
    biometric_verification = serializers.DictField(required=False, allow_empty=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    gps_lat = serializers.FloatField(required=False, allow_null=True)
    gps_lng = serializers.FloatField(required=False, allow_null=True)

    @staticmethod
    def _is_valid_phone(value: str) -> bool:
        stripped = value.strip()
        return (
            stripped.startswith("+")
            and stripped[1:].isdigit()
            and 10 <= len(stripped[1:]) <= 14
            and bool(ZAMBIAN_PHONE_RE.match(stripped))
        )

    def validate_password(self, value):
        cleaned = str(value or "")
        if not cleaned:
            return ""
        validate_password(cleaned)
        return cleaned

    def validate_phone_number(self, value):
        normalized = normalize_phone_number(value)
        if not self._is_valid_phone(normalized):
            raise serializers.ValidationError("Phone number must be in international format, e.g. +260XXXXXXXXX.")
        return normalized

    def validate_mobile_money_number(self, value):
        if not value:
            return ""
        normalized = normalize_phone_number(value)
        if not self._is_valid_phone(normalized):
            raise serializers.ValidationError("Mobile money number must be in international format, e.g. +260XXXXXXXXX.")
        return normalized

    def validate_date_of_birth(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("Date of birth cannot be in the future.")
        return value

    def validate_nrc_number(self, value):
        normalized = normalize_nrc_number(value)
        if len(normalized.split("/")) != 3:
            raise serializers.ValidationError("NRC format must be XXXXXX/XX/X.")
        return normalized

    def validate_biometric_verification(self, value):
        if not value:
            return {}

        embedding = value.get("face_template") or []
        if not isinstance(embedding, list):
            raise serializers.ValidationError({"face_template": "Face template must be a list of numbers."})
        if len(embedding) != 512:
            raise serializers.ValidationError({"face_template": "Face template must be 512 dimensions."})

        normalized = []
        for item in embedding:
            try:
                normalized.append(float(item))
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError({"face_template": "Face template values must be numbers."}) from exc

        return {
            "status": "SELF_ENROLLED_PENDING_HANDSHAKE",
            "template_source": str(value.get("template_source") or "web_face_api")[:80],
            "capture_method": str(value.get("capture_method") or "live_camera")[:80],
            "liveness_check": str(value.get("liveness_check") or "camera_stream_capture")[:80],
            "face_template": normalized,
            "face_template_dimensions": len(normalized),
            "nrc_front_image_uploaded": bool(value.get("nrc_front_image_uploaded")),
            "nrc_front_image_name": str(value.get("nrc_front_image_name") or "")[:255],
            "nrc_back_image_uploaded": bool(value.get("nrc_back_image_uploaded")),
            "nrc_back_image_name": str(value.get("nrc_back_image_name") or "")[:255],
        }

    def validate(self, attrs):
        total_land = attrs["total_land_hectares"]
        cultivated_land = attrs["cultivated_hectares"]

        if cultivated_land > total_land:
            raise serializers.ValidationError({
                "cultivated_hectares": "Cultivated land cannot be greater than total land.",
            })

        payout_method = attrs["payout_method"]
        mobile_money_number = attrs.get("mobile_money_number", "").strip()
        bank_name = attrs.get("bank_name", "").strip()
        bank_account_number = attrs.get("bank_account_number", "").strip()

        if payout_method == "mobile_money" and not mobile_money_number:
            raise serializers.ValidationError({"mobile_money_number": "Mobile money number is required."})
        if payout_method == "bank_transfer":
            if not bank_name:
                raise serializers.ValidationError({"bank_name": "Bank name is required for bank transfer."})
            if not bank_account_number:
                raise serializers.ValidationError({
                    "bank_account_number": "Bank account number is required for bank transfer.",
                })

        attrs["first_name"] = attrs["first_name"].strip()
        attrs["last_name"] = attrs["last_name"].strip()
        attrs["district"] = attrs["district"].strip()
        attrs["camp_extension"] = attrs["camp_extension"].strip()
        attrs["village"] = attrs.get("village", "").strip()
        attrs["ward"] = attrs.get("ward", "").strip()
        attrs["primary_crop"] = attrs["primary_crop"].strip()
        attrs["email"] = attrs.get("email", "").strip()
        attrs["mobile_money_number"] = mobile_money_number if payout_method == "mobile_money" else ""
        attrs["bank_name"] = bank_name if payout_method == "bank_transfer" else ""
        attrs["bank_account_number"] = bank_account_number if payout_method == "bank_transfer" else ""
        attrs["secondary_crops"] = [item.strip() for item in attrs.get("secondary_crops", []) if item.strip()]
        return attrs


class UserSerializer(serializers.ModelSerializer):
    """Read-only representation of the authenticated user."""

    created_at = serializers.DateTimeField(source="date_joined", read_only=True)
    is_verified = serializers.SerializerMethodField()
    is_nominee_only = serializers.SerializerMethodField()
    nominee_context = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "phone_number",
            "role",
            "province",
            "district",
            "camp_extension",
            "district_id",
            "camp_id",
            "must_change_password",
            "is_active",
            "is_verified",
            "is_nominee_only",
            "nominee_context",
            "created_at",
        ]
        read_only_fields = fields

    def get_is_verified(self, obj):
        farmer = getattr(obj, "farmer_profile", None)
        return farmer.is_verified if farmer else None

    def _active_nominees(self, obj):
        try:
            from apps.farmers.models import FarmerNominee

            return list(
                FarmerNominee.objects.select_related("farmer").filter(
                    user=obj,
                    status=FarmerNominee.Status.ACTIVE,
                )
            )
        except Exception:
            return []

    def get_is_nominee_only(self, obj):
        has_primary_farmer = hasattr(obj, "farmer_profile")
        return obj.role == "farmer" and not has_primary_farmer and bool(self._active_nominees(obj))

    def get_nominee_context(self, obj):
        nominees = self._active_nominees(obj)
        return {
            "assignments_count": len(nominees),
            "permissions": sorted({permission for nominee in nominees for permission in nominee.permission_summary}),
            "assignments": [
                {
                    "id": str(nominee.id),
                    "farmer_id": nominee.farmer.farmer_id_display or str(nominee.farmer_id),
                    "farmer_uuid": str(nominee.farmer_id),
                    "farmer_name": nominee.farmer.full_name,
                    "can_deliver_crop": nominee.can_deliver_crop,
                    "can_receive_payment": nominee.can_receive_payment,
                }
                for nominee in nominees
            ],
        }


class SessionMeSerializer(serializers.Serializer):
    authenticated = serializers.BooleanField()
    user = UserSerializer()


class UserDraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserDraft
        fields = ["key", "payload", "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_key(self, value):
        key = str(value or "").strip()
        if len(key) < 1:
            raise serializers.ValidationError("key is required.")
        if len(key) > 128:
            raise serializers.ValidationError("key is too long.")
        return key


class SecuritySettingsSerializer(serializers.Serializer):
    """Combined account security posture (reads User + preference flag)."""

    must_change_password = serializers.BooleanField(read_only=True)
    last_login = serializers.DateTimeField(allow_null=True, read_only=True)
    last_login_ip = serializers.CharField(allow_null=True, allow_blank=True, read_only=True)
    failed_login_attempts = serializers.IntegerField(read_only=True)
    locked_until = serializers.DateTimeField(allow_null=True, read_only=True)
    two_factor_enabled = serializers.BooleanField()


class NotificationChannelPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPreference
        fields = ["sms_notifications", "email_notifications", "push_notifications", "updated_at"]
        read_only_fields = ["updated_at"]


class UserPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserPreference
        fields = [
            "language",
            "timezone",
            "sms_notifications",
            "email_notifications",
            "push_notifications",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def validate_timezone(self, value):
        normalized = str(value or "").strip()
        if normalized not in available_timezones():
            raise serializers.ValidationError("Unsupported timezone.")
        return normalized


class TokenResponseSerializer(serializers.Serializer):
    """JWT token pair returned on successful login / OTP verify."""

    access = serializers.CharField()
    refresh = serializers.CharField()
    user = UserSerializer()
    must_change_password = serializers.BooleanField(required=False)
    message = serializers.CharField(required=False)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """SimpleJWT serializer with Ulimi Connect user claims."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["full_name"] = user.full_name
        token["phone_number"] = user.phone_number
        token["role"] = user.role
        token["province"] = user.province
        token["district"] = user.district
        token["camp_extension"] = user.camp_extension
        token["district_id"] = str(user.district_id or "")
        token["camp_id"] = str(user.camp_id or "")
        token["must_change_password"] = bool(user.must_change_password)

        if user.role == "farmer":
            farmer_profile = getattr(user, "farmer_profile", None)
            if farmer_profile:
                # Expose the human-readable farmer code (e.g. UC-NDO-2026-00001) as farmer_id.
                # Internal UUID is available as farmer_uuid for API lookups.
                token["farmer_id"] = farmer_profile.farmer_id_display or str(farmer_profile.id)
                token["farmer_uuid"] = str(farmer_profile.id)
            else:
                token["farmer_id"] = None
                token["farmer_uuid"] = None
        return token


class UserCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=15)
    role = serializers.CharField(max_length=40)
    camp_id = serializers.UUIDField(required=False, allow_null=True)
    district_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_full_name(self, value):
        normalized = " ".join(str(value or "").split())
        if not normalized:
            raise serializers.ValidationError("Full name is required.")
        return normalized

    def validate_role(self, value):
        normalized = str(value or "").strip().lower()
        if normalized == "farmer" or normalized not in UserCreationService.flat_creatable_roles():
            raise serializers.ValidationError("This role cannot be created via this endpoint.")

        request = self.context.get("request")
        creator = getattr(request, "user", None)
        if creator and getattr(creator, "is_authenticated", False):
            if ROLE_HIERARCHY.get(normalized, 0) >= ROLE_HIERARCHY.get(creator.role, 0):
                raise serializers.ValidationError("You cannot create a user with an equal or higher role.")
        return normalized

    def validate_phone_number(self, value):
        normalized = str(value or "").replace(" ", "").strip()
        if not ZAMBIAN_PHONE_RE.match(normalized):
            raise serializers.ValidationError("Enter a valid Zambian phone number.")
        if normalized.startswith("0"):
            normalized = f"+260{normalized[1:]}"
        elif normalized.startswith("260"):
            normalized = f"+{normalized}"
        return normalized

    def validate_email(self, value):
        normalized = str(value or "").strip().lower()
        validate_email(normalized)
        return normalized


class UserListSerializer(serializers.ModelSerializer):
    created_at = serializers.DateTimeField(source="date_joined", read_only=True)
    role_display = serializers.SerializerMethodField()
    district = serializers.CharField(read_only=True)
    camp = serializers.CharField(source="camp_extension", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "full_name",
            "email",
            "phone_number",
            "role",
            "role_display",
            "is_active",
            "created_at",
            "last_login",
            "district_id",
            "camp_id",
            "district",
            "camp",
            "must_change_password",
        ]
        read_only_fields = fields

    def get_role_display(self, obj):
        return obj.role.replace("_", " ").title()


class UserDetailSerializer(serializers.ModelSerializer):
    created_at = serializers.DateTimeField(source="date_joined", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "full_name",
            "email",
            "phone_number",
            "role",
            "is_active",
            "district_id",
            "camp_id",
            "district",
            "camp_extension",
            "must_change_password",
            "created_at",
            "last_login",
        ]
        read_only_fields = ["id", "email", "role", "must_change_password", "created_at", "last_login", "district", "camp_extension"]

    def validate_full_name(self, value):
        normalized = " ".join(str(value or "").split())
        if not normalized:
            raise serializers.ValidationError("Full name is required.")
        return normalized

    def validate_phone_number(self, value):
        normalized = str(value or "").replace(" ", "").strip()
        if not ZAMBIAN_PHONE_RE.match(normalized):
            raise serializers.ValidationError("Enter a valid Zambian phone number.")
        if normalized.startswith("0"):
            normalized = f"+260{normalized[1:]}"
        elif normalized.startswith("260"):
            normalized = f"+{normalized}"

        queryset = User.objects.filter(phone_number=normalized)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError("Phone already registered")
        return normalized

    def validate(self, attrs):
        role = getattr(self.instance, "role", None)
        camp_id = attrs.get("camp_id", getattr(self.instance, "camp_id", None))
        district_id = attrs.get("district_id", getattr(self.instance, "district_id", None))
        if role in ROLES_REQUIRING_CAMP and not camp_id:
            raise serializers.ValidationError({"camp_id": "This role requires a camp assignment."})
        if role in ROLES_REQUIRING_DISTRICT and not district_id:
            raise serializers.ValidationError({"district_id": "This role requires a district assignment."})
        return attrs


class DeactivateUserSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True)


class UserBulkOperationsSerializer(serializers.Serializer):
    operation = serializers.ChoiceField(choices=["deactivate", "reset_otp", "resend_email"])
    user_ids = serializers.ListField(
        child=serializers.UUIDField(),
        min_length=1,
        max_length=200,
    )
    reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["operation"] == "deactivate" and not str(attrs.get("reason") or "").strip():
            raise serializers.ValidationError({"reason": "A reason is required for bulk deactivate."})
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, style={"input_type": "password"})
    new_password = serializers.CharField(write_only=True, style={"input_type": "password"})
    confirm_password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        current_password = attrs["current_password"]
        new_password = attrs["new_password"]
        confirm_password = attrs["confirm_password"]

        if new_password != confirm_password:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        if new_password == current_password:
            raise serializers.ValidationError({"new_password": "New password must differ from current password."})
        validate_password(new_password, self.context.get("user"))
        return attrs
