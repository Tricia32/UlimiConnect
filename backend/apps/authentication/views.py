"""
Authentication API views.
"""
from importlib import import_module
from ipaddress import ip_address
import logging
from typing import Any, cast
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, status
from rest_framework import serializers as drf_serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.response import Response
from rest_framework.views import APIView

from utils.pagination import UlimiConnectCursorPagination

api_utils = import_module("utils.api")
log_audit_event = import_module("utils.audit").log_audit_event
logger = logging.getLogger(__name__)

from .serializers import (
    ChangePasswordSerializer,
    DeactivateUserSerializer,
    FarmerSignupSerializer,
    GoogleIdTokenSerializer,
    LoginSerializer,
    OTPRequestSerializer,
    OTPVerifySerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PasswordResetVerifySerializer,
    SignupOTPRequestSerializer,
    TokenResponseSerializer,
    SessionMeSerializer,
    UserBulkOperationsSerializer,
    UserCreateSerializer,
    UserDetailSerializer,
    UserListSerializer,
    UserPreferenceSerializer,
    UserSerializer,
)
from .models import User, UserPreference
from .permissions import IsPlatformStaff
from apps.notifications.models import NotificationLog
from apps.notifications.services import EmailService, SMSService
from config.storage import r2_storage
from .services import (
    CREATABLE_ROLES,
    OTPExpiredError,
    OTPInvalidError,
    OTPMaxAttemptsError,
    AccountLockedError,
    OfflineCodeService,
    OTPService,
    TokenService,
    UserCreationService,
    UserService,
)
from .google_oauth import get_or_create_user_from_google, verify_google_id_token

# Farmers and buyers register with a phone number (their email may be an internal
# placeholder), so their one-time codes go by SMS. Staff receive codes by email.
SMS_OTP_ROLES = {"farmer", "buyer", "driver"}


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: SessionMeSerializer})
    def get(self, request):
        payload = {"authenticated": True, "user": request.user}
        return api_utils.data_response(SessionMeSerializer(payload).data, status.HTTP_200_OK)


class UserPreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_preferences(self, request):
        preferences, _created = UserPreference.objects.get_or_create(user=request.user)
        return preferences

    @extend_schema(responses={200: UserPreferenceSerializer})
    def get(self, request):
        return api_utils.data_response(
            UserPreferenceSerializer(self._get_preferences(request)).data,
            status.HTTP_200_OK,
        )

    @extend_schema(request=UserPreferenceSerializer, responses={200: UserPreferenceSerializer})
    def patch(self, request):
        preferences = self._get_preferences(request)
        serializer = UserPreferenceSerializer(preferences, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return api_utils.data_response(serializer.data, status.HTTP_200_OK)


class UserPreferencesTimezoneView(APIView):
    """GET/PATCH timezone only — `PATCH /api/v1/settings/user-preferences/timezone/`."""

    permission_classes = [IsAuthenticated]

    def _get_preferences(self, request):
        preferences, _created = UserPreference.objects.get_or_create(user=request.user)
        return preferences

    @extend_schema(
        summary="Current user timezone",
        responses={200: inline_serializer(name="UserTimezonePayload", fields={"timezone": drf_serializers.CharField()})},
    )
    def get(self, request):
        prefs = self._get_preferences(request)
        return api_utils.data_response({"timezone": prefs.timezone}, status.HTTP_200_OK)

    @extend_schema(
        summary="Update user timezone",
        request=inline_serializer(name="UserTimezonePatch", fields={"timezone": drf_serializers.CharField()}),
        responses={200: inline_serializer(name="UserTimezonePayloadPatch", fields={"timezone": drf_serializers.CharField()})},
    )
    def patch(self, request):
        prefs = self._get_preferences(request)
        serializer = UserPreferenceSerializer(prefs, data={"timezone": request.data.get("timezone")}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return api_utils.data_response({"timezone": serializer.data["timezone"]}, status.HTTP_200_OK)


class GoogleOAuthView(APIView):
    """POST /api/v1/auth/google/ — Google ID token from GIS → JWT pair."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=GoogleIdTokenSerializer, responses={200: TokenResponseSerializer})
    def post(self, request):
        if not getattr(settings, "GOOGLE_OAUTH_CLIENT_IDS", ()):
            return api_utils.detail_response(
                "Google sign-in is not configured on this server.",
                status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        serializer = GoogleIdTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        raw_token = validated["id_token"]

        try:
            claims = verify_google_id_token(raw_token)
        except RuntimeError as exc:
            log_audit_event(
                "auth_google_rejected",
                reason="DEPENDENCY_MISSING",
                detail=str(exc)[:200],
                ip_address=LoginView._client_ip(request),
            )
            return api_utils.detail_response(
                "Google sign-in is not available on this server.",
                status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if not claims:
            log_audit_event("auth_google_rejected", reason="INVALID_TOKEN", ip_address=LoginView._client_ip(request))
            return api_utils.detail_response("Invalid Google credential.", status.HTTP_401_UNAUTHORIZED)

        try:
            user = get_or_create_user_from_google(claims)
        except ValueError as exc:
            log_audit_event(
                "auth_google_rejected",
                reason="USER_ERROR",
                detail=str(exc)[:200],
                ip_address=LoginView._client_ip(request),
            )
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)

        ip = LoginView._client_ip(request)
        UserService.update_last_login(user, ip_address=ip)
        tokens = TokenService.get_tokens_for_user(user)
        log_audit_event("auth_google_success", user_id=user.id, email=user.email, ip_address=ip)
        payload = {"user": user, **tokens}
        return api_utils.data_response(TokenResponseSerializer(payload).data, status.HTTP_200_OK)


class LoginView(APIView):
    """POST /api/v1/auth/login/ — identifier + password → JWT tokens."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @staticmethod
    def _invalid_credentials_response():
        return api_utils.detail_response("Invalid credentials.", status.HTTP_401_UNAUTHORIZED)

    @staticmethod
    def _otp_required_response():
        return api_utils.detail_response(
            "Please complete sign-in using the OTP sent to your registered device or email.",
            status.HTTP_403_FORBIDDEN,
        )

    @staticmethod
    def _locked_response(exc: AccountLockedError):
        retry_after = int((exc.locked_until - timezone.now()).total_seconds())
        response = Response(
            {"detail": "Account is temporarily locked due to failed login attempts."},
            status=status.HTTP_423_LOCKED,
        )
        response["Retry-After"] = max(retry_after, 1)
        return response

    @staticmethod
    def _client_ip(request):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        candidates = (forwarded.split(",", 1)[0].strip(), request.META.get("REMOTE_ADDR", ""))
        for candidate in candidates:
            try:
                return str(ip_address(candidate))
            except ValueError:
                continue
        return None

    @extend_schema(request=LoginSerializer, responses={200: TokenResponseSerializer})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]
        ip = self._client_ip(request)

        try:
            user = UserService.authenticate_user(
                identifier=identifier,
                password=validated["password"],
            )
        except AccountLockedError as exc:
            log_audit_event("auth_login_locked", identifier=identifier, ip_address=ip)
            return self._locked_response(exc)

        if user is None:
            log_audit_event("auth_login_failed", identifier=identifier, ip_address=ip)
            return self._invalid_credentials_response()

        log_audit_event("auth_login_rejected_requires_otp", user_id=user.id, identifier=identifier, ip_address=ip)
        return self._otp_required_response()


class OTPRequestView(APIView):
    """POST /api/v1/auth/otp/request/ — validates password if provided, then sends *login* OTP.

    If the client omits ``password``, the user is resolved by identifier only (staff phone/email/NRC).
    For users who forgot their password, use ``/api/v1/auth/password-reset/request/`` instead so a
    dedicated reset code is sent (never mix login OTP with password-reset confirm).
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    @staticmethod
    def _generic_otp_response():
        return api_utils.detail_response("OTP sent successfully.")

    @extend_schema(
        request=OTPRequestSerializer,
        responses={
            200: inline_serializer(
                name="OTPRequestResponse",
                fields={"detail": drf_serializers.CharField()},
            )
        },
    )
    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]
        password = str(validated.get("password") or "")

        if password:
            try:
                user = UserService.authenticate_user(identifier=identifier, password=password)
            except AccountLockedError as exc:
                log_audit_event("auth_otp_request_locked", identifier=identifier)
                return LoginView._locked_response(exc)
        else:
            user = UserService.get_by_identifier(identifier)
            if user is not None:
                if not user.is_active:
                    user = None
                else:
                    now = timezone.now()
                    if user.locked_until and user.locked_until > now:
                        log_audit_event("auth_otp_request_locked", identifier=identifier)
                        return LoginView._locked_response(AccountLockedError(user.locked_until))

        if user is None:
            log_audit_event("auth_otp_requested_invalid_credentials", identifier=identifier)
            return LoginView._invalid_credentials_response()

        otp_code = OTPService.generate_otp(user.phone_number)
        if user.role in SMS_OTP_ROLES:
            result = SMSService.send(user.phone_number, f"Your Ulimi Connect OTP is {otp_code}. Do not share this code with anyone.")
            if result.status == NotificationLog.Status.FAILED:
                logger.warning("Login OTP SMS failed for %s: %s", user.phone_number, result.provider_response)
                if not settings.DEBUG:
                    return api_utils.detail_response(
                        "Failed to send verification code. Please try again.",
                        status.HTTP_502_BAD_GATEWAY,
                    )
        elif user.email:
            EmailService.send(to_email=user.email, subject="Ulimi Connect Login OTP", body=f"Your Ulimi Connect login OTP is {otp_code}. Do not share this code with anyone.")
            
        log_audit_event("auth_otp_requested", user_id=user.id, phone_number=user.phone_number, identifier=identifier)

        return self._generic_otp_response()


class OTPVerifyView(APIView):
    """POST /api/v1/auth/otp/verify/ — verify OTP code → JWT tokens."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    ERROR_STATUS_MAP = {
        OTPInvalidError: ("Invalid OTP.", status.HTTP_400_BAD_REQUEST),
        OTPExpiredError: ("OTP expired.", status.HTTP_400_BAD_REQUEST),
        OTPMaxAttemptsError: (
            "Maximum OTP attempts exceeded.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        ),
    }

    @extend_schema(request=OTPVerifySerializer, responses={200: TokenResponseSerializer})
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]
        lookup_user = UserService.get_by_identifier(identifier)
        phone_number = getattr(lookup_user, "phone_number", None)

        if not phone_number:
            log_audit_event("auth_otp_verify_failed", identifier=identifier, reason="USER_NOT_FOUND")
            return LoginView._invalid_credentials_response()

        try:
            OTPService.verify_otp(
                phone_number=phone_number,
                otp=validated["otp"],
            )
        except tuple(self.ERROR_STATUS_MAP) as exc:
            detail, error_status = self.ERROR_STATUS_MAP[type(exc)]
            log_audit_event(
                "auth_otp_verify_failed",
                identifier=identifier,
                phone_number=phone_number,
                reason=type(exc).__name__,
            )
            return api_utils.detail_response(detail, error_status)

        try:
            user = UserService.authenticate_otp_user(identifier)
        except AccountLockedError as exc:
            log_audit_event("auth_otp_verify_locked", identifier=identifier, phone_number=phone_number)
            return LoginView._locked_response(exc)

        if user is None:
            log_audit_event(
                "auth_otp_verify_failed",
                identifier=identifier,
                phone_number=phone_number,
                reason="USER_NOT_FOUND_OR_INACTIVE",
            )
            return LoginView._invalid_credentials_response()

        ip = LoginView._client_ip(request)
        UserService.update_last_login(user, ip_address=ip)
        tokens = TokenService.get_tokens_for_user(user)
        log_audit_event("auth_otp_verified", user_id=user.id, phone_number=user.phone_number, identifier=identifier, ip_address=ip)
        payload = {
            "user": user,
            **tokens,
        }
        if user.must_change_password:
            payload["must_change_password"] = True
            payload["message"] = "You must change your password before continuing."

        return api_utils.data_response(TokenResponseSerializer(payload).data, status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    """POST /api/v1/auth/password-reset/request/ — send reset OTP (identifier only; never requires password)."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    _GENERIC_DETAIL = (
        "If an account exists for this email, phone number, or NRC, a password reset code has been sent."
    )

    @extend_schema(
        request=PasswordResetRequestSerializer,
        responses={
            200: inline_serializer(
                name="PasswordResetRequestResponse",
                fields={"detail": drf_serializers.CharField()},
            )
        },
    )
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]

        user = UserService.get_by_identifier(identifier)
        if user is None or not user.is_active:
            log_audit_event("auth_password_reset_request_unknown", identifier=identifier)
            return api_utils.detail_response(self._GENERIC_DETAIL, status.HTTP_200_OK)

        now = timezone.now()
        if user.locked_until and user.locked_until > now:
            log_audit_event("auth_password_reset_request_locked", identifier=identifier, user_id=user.id)
            return api_utils.detail_response(self._GENERIC_DETAIL, status.HTTP_200_OK)

        otp_code = OTPService.generate_password_reset_otp(user.phone_number)
        if user.role in SMS_OTP_ROLES:
            SMSService.send(
                user.phone_number,
                f"Your Ulimi Connect password reset code is {otp_code}. Do not share this code with anyone.",
            )
        elif user.email:
            EmailService.send(
                to_email=user.email,
                subject="Ulimi Connect password reset",
                body=(
                    f"Your Ulimi Connect password reset code is {otp_code}. "
                    "It expires in a few minutes. Do not share this code with anyone."
                ),
            )
        else:
            log_audit_event(
                "auth_password_reset_request_no_channel",
                user_id=user.id,
                identifier=identifier,
            )
            return api_utils.detail_response(self._GENERIC_DETAIL, status.HTTP_200_OK)

        log_audit_event("auth_password_reset_requested", user_id=user.id, identifier=identifier)
        return api_utils.detail_response(self._GENERIC_DETAIL, status.HTTP_200_OK)


class PasswordResetVerifyView(APIView):
    """POST /api/v1/auth/password-reset/verify/ — verify reset OTP and issue a short-lived reset token."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    ERROR_STATUS_MAP = {
        OTPInvalidError: ("Invalid OTP.", status.HTTP_400_BAD_REQUEST),
        OTPExpiredError: ("OTP expired.", status.HTTP_400_BAD_REQUEST),
        OTPMaxAttemptsError: (
            "Maximum OTP attempts exceeded.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        ),
    }

    @extend_schema(
        request=PasswordResetVerifySerializer,
        responses={
            200: inline_serializer(
                name="PasswordResetVerifyResponse",
                fields={
                    "detail": drf_serializers.CharField(),
                    "reset_token": drf_serializers.CharField(),
                    "token": drf_serializers.CharField(),
                },
            )
        },
    )
    def post(self, request):
        serializer = PasswordResetVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]
        lookup_user = UserService.get_by_identifier(identifier)
        phone_number = getattr(lookup_user, "phone_number", None)

        if not phone_number:
            log_audit_event("auth_password_reset_verify_failed", identifier=identifier, reason="USER_NOT_FOUND")
            return LoginView._invalid_credentials_response()

        try:
            OTPService.verify_password_reset_otp(
                phone_number=phone_number,
                otp=validated["otp"],
            )
        except tuple(self.ERROR_STATUS_MAP) as exc:
            detail, error_status = self.ERROR_STATUS_MAP[type(exc)]
            log_audit_event(
                "auth_password_reset_verify_failed",
                identifier=identifier,
                phone_number=phone_number,
                reason=type(exc).__name__,
            )
            return api_utils.detail_response(detail, error_status)

        try:
            user = UserService.authenticate_otp_user(identifier)
        except AccountLockedError as exc:
            log_audit_event("auth_password_reset_verify_locked", identifier=identifier, phone_number=phone_number)
            return LoginView._locked_response(exc)

        if user is None:
            log_audit_event(
                "auth_password_reset_verify_failed",
                identifier=identifier,
                phone_number=phone_number,
                reason="USER_NOT_FOUND_OR_INACTIVE",
            )
            return LoginView._invalid_credentials_response()

        reset_token = OTPService.generate_password_reset_token(phone_number=phone_number, identifier=identifier)
        log_audit_event(
            "auth_password_reset_verified",
            user_id=user.id,
            identifier=identifier,
            phone_number=phone_number,
        )
        return api_utils.data_response(
            {
                "detail": "Reset code verified successfully.",
                "reset_token": reset_token,
                "token": reset_token,
            },
            status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    """POST /api/v1/auth/password-reset/confirm/ — set a new password after OTP or reset-token validation."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    ERROR_STATUS_MAP = {
        OTPInvalidError: ("Invalid OTP.", status.HTTP_400_BAD_REQUEST),
        OTPExpiredError: ("OTP expired.", status.HTTP_400_BAD_REQUEST),
        OTPMaxAttemptsError: (
            "Maximum OTP attempts exceeded.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        ),
    }

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: TokenResponseSerializer})
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        identifier = validated["identifier"]
        reset_token = validated.get("reset_token") or ""
        otp = validated.get("otp") or ""
        lookup_user = UserService.get_by_identifier(identifier)
        phone_number = getattr(lookup_user, "phone_number", None)

        if not phone_number:
            log_audit_event(
                "auth_password_reset_confirm_failed",
                identifier=identifier,
                reason="USER_NOT_FOUND",
            )
            return LoginView._invalid_credentials_response()

        if reset_token:
            token_context = OTPService.consume_password_reset_token(reset_token)
            if not token_context:
                log_audit_event(
                    "auth_password_reset_confirm_failed",
                    identifier=identifier,
                    phone_number=phone_number,
                    reason="INVALID_RESET_TOKEN",
                )
                return api_utils.detail_response("Invalid reset token.", status.HTTP_400_BAD_REQUEST)

            token_identifier = token_context.get("identifier")
            token_phone_number = token_context.get("phone_number")
            if token_identifier != identifier or token_phone_number != phone_number:
                log_audit_event(
                    "auth_password_reset_confirm_failed",
                    identifier=identifier,
                    phone_number=phone_number,
                    reason="RESET_TOKEN_MISMATCH",
                )
                return api_utils.detail_response("Invalid reset token.", status.HTTP_400_BAD_REQUEST)
        elif otp:
            try:
                OTPService.verify_password_reset_otp(
                    phone_number=phone_number,
                    otp=otp,
                )
            except tuple(self.ERROR_STATUS_MAP) as exc:
                detail, error_status = self.ERROR_STATUS_MAP[type(exc)]
                log_audit_event(
                    "auth_password_reset_confirm_failed",
                    identifier=identifier,
                    phone_number=phone_number,
                    reason=type(exc).__name__,
                )
                return api_utils.detail_response(detail, error_status)
        else:
            return api_utils.detail_response("Reset token or OTP is required.", status.HTTP_400_BAD_REQUEST)

        try:
            user = UserService.authenticate_otp_user(identifier)
        except AccountLockedError as exc:
            log_audit_event("auth_password_reset_confirm_locked", identifier=identifier, phone_number=phone_number)
            return LoginView._locked_response(exc)

        if user is None:
            log_audit_event(
                "auth_password_reset_confirm_failed",
                identifier=identifier,
                phone_number=phone_number,
                reason="USER_NOT_FOUND_OR_INACTIVE",
            )
            return LoginView._invalid_credentials_response()

        new_password = validated["new_password"]
        user.set_password(new_password)
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        TokenService.blacklist_user_tokens(user)

        ip = LoginView._client_ip(request)
        UserService.update_last_login(user, ip_address=ip)
        tokens = TokenService.get_tokens_for_user(user)
        log_audit_event("auth_password_reset_completed", user_id=user.id, identifier=identifier, ip_address=ip)
        payload = {
            "user": user,
            **tokens,
            "message": "Password reset successful.",
        }
        return api_utils.data_response(TokenResponseSerializer(payload).data, status.HTTP_200_OK)


class SignupOTPRequestView(APIView):
    """POST /api/v1/auth/signup/otp/request/ — send OTP for public farmer signup."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    @extend_schema(
        request=SignupOTPRequestSerializer,
        responses={
            200: inline_serializer(
                name="SignupOTPRequestResponse",
                fields={"detail": drf_serializers.CharField()},
            )
        },
    )
    def post(self, request):
        serializer = SignupOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        phone_number = validated["phone_number"]

        if UserService.get_by_phone(phone_number):
            raise ValidationError({"phone_number": "An account with this phone number already exists."})

        otp_code = OTPService.generate_otp(phone_number)
        result = SMSService.send(phone_number, f"Your Ulimi Connect verification code is {otp_code}. Do not share this code with anyone.")
        if result.status == NotificationLog.Status.FAILED:
            logger.warning("Signup OTP SMS failed for %s: %s", phone_number, result.provider_response)
            if not settings.DEBUG:
                return api_utils.detail_response(
                    "Failed to send verification code. Please try again.",
                    status.HTTP_502_BAD_GATEWAY,
                )

        signup_password = str(validated.get("password") or "") or getattr(
            settings,
            "DEFAULT_FARMER_PASSWORD",
            getattr(settings, "DEFAULT_STAFF_PASSWORD", "UlimiConnect@123"),
        )
        OTPService.cache_signup_password(phone_number, signup_password)
        log_audit_event("auth_signup_otp_requested", phone_number=phone_number)
        return api_utils.detail_response("OTP sent successfully.")


class SignupOTPVerifyView(APIView):
    """POST /api/v1/auth/signup/otp/verify/ — verify OTP for public farmer signup."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    @extend_schema(
        request=OTPVerifySerializer,
        responses={
            200: inline_serializer(
                name="SignupOTPVerifyResponse",
                fields={"detail": drf_serializers.CharField()},
            )
        },
    )
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        phone_number = validated["phone_number"]

        try:
            OTPService.verify_otp(phone_number=phone_number, otp=validated["otp"])
        except tuple(OTPVerifyView.ERROR_STATUS_MAP) as exc:
            detail, error_status = OTPVerifyView.ERROR_STATUS_MAP[type(exc)]
            log_audit_event(
                "auth_signup_otp_verify_failed",
                phone_number=phone_number,
                reason=type(exc).__name__,
            )
            return api_utils.detail_response(detail, error_status)

        OTPService.mark_signup_phone_verified(phone_number)
        log_audit_event("auth_signup_otp_verified", phone_number=phone_number)
        return api_utils.detail_response("Phone number verified successfully.")


class FarmerSignupView(APIView):
    """POST /api/v1/auth/farmer-signup/ — public farmer self-registration."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    @extend_schema(
        request=FarmerSignupSerializer,
        responses={
            201: inline_serializer(
                name="FarmerSignupResponse",
                fields={
                    "detail": drf_serializers.CharField(),
                    "farmer_id": drf_serializers.UUIDField(),
                    "user_id": drf_serializers.UUIDField(),
                },
            )
        },
    )
    def post(self, request):
        serializer = FarmerSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)
        phone_number = validated["phone_number"]

        if UserService.get_by_phone(phone_number):
            raise ValidationError("An account with this phone number already exists.")

        email = validated.get("email") or None
        if email and User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")

        if not OTPService.is_signup_phone_verified(phone_number):
            raise ValidationError("Phone number must be verified with OTP before registration.")

        cached_password = OTPService.get_signup_password(phone_number) or (validated.get("password") or "")
        if not cached_password:
            OTPService.clear_signup_session(phone_number)
            raise ValidationError("Your sign-up session expired. Start again to set a password and verify your phone number.")

        validated["password"] = cached_password

        try:
            user, farmer = UserService.register_farmer_signup(validated)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        OTPService.clear_signup_session(phone_number)
        log_audit_event("auth_farmer_signup_completed", user_id=user.id, farmer_id=farmer.id, phone_number=phone_number)
        return api_utils.data_response(
            {
                "detail": "Farmer registration submitted successfully.",
                # Human-readable farmer code (e.g. UC-NDO-2026-00001) used for display.
                "farmer_id": farmer.farmer_id_display or str(farmer.id),
                "farmer_id_display": farmer.farmer_id_display or str(farmer.id),
                # Raw UUID — used for API lookups (/farmers/<uuid>/).
                "farmer_uuid": str(farmer.id),
                "user_id": str(user.id),
            },
            status.HTTP_201_CREATED,
        )


class FarmerNRCUploadURLView(APIView):
    """GET /api/v1/auth/nrc-upload-url/ — public presigned URL for NRC photo upload during signup."""

    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            inline_serializer(
                name="NRCUploadURLParams",
                fields={
                    "side": drf_serializers.ChoiceField(choices=["front", "back"]),
                    "temp_id": drf_serializers.CharField(required=False),
                },
            )
        ],
        responses={
            200: inline_serializer(
                name="NRCUploadURLResponse",
                fields={
                    "upload_url": drf_serializers.URLField(),
                    "key": drf_serializers.CharField(),
                    "temp_id": drf_serializers.CharField(),
                    "expires_in": drf_serializers.IntegerField(),
                },
            ),
            400: inline_serializer(
                name="NRCUploadURLError",
                fields={"error": drf_serializers.CharField()},
            ),
        },
    )
    def get(self, request):
        side = request.query_params.get("side")
        if side not in ("front", "back"):
            raise ValidationError("side must be 'front' or 'back'.")

        temp_id = request.query_params.get("temp_id") or str(uuid.uuid4())
        key_method = (
            r2_storage.farmer_nrc_front_key
            if side == "front"
            else r2_storage.farmer_nrc_back_key
        )
        key = key_method(temp_id)

        token = None
        if r2_storage.uses_local_media_fallback():
            from django.core import signing

            token = signing.dumps(
                {"key": key, "content_type": "image/jpeg"},
                salt="direct-media-upload",
            )

        payload = r2_storage.generate_presigned_upload_url(
            key=key,
            content_type="image/jpeg",
            expires_in=300,
            request=request,
            token=token,
        )
        return api_utils.data_response({
            "upload_url": payload["url"],
            "key": payload["key"],
            "temp_id": temp_id,
            "expires_in": payload["expires_in"],
        })


class RegistrationLocationOptionsView(APIView):
    """GET /api/v1/auth/registration-locations/ — province/district/camp hierarchy."""

    permission_classes = [AllowAny]

    @extend_schema(
        responses={
            200: inline_serializer(
                name="RegistrationLocationOptionsResponse",
                fields={
                    "towns_available": drf_serializers.BooleanField(),
                    "provinces": drf_serializers.ListField(),
                },
            )
        },
    )
    def get(self, request):
        farmer_service = import_module("apps.farmers.services").FarmerService
        return api_utils.data_response(farmer_service.get_registration_locations(), status.HTTP_200_OK)


class LogoutView(APIView):
    """POST /api/v1/auth/logout/ — blacklist the refresh token."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=inline_serializer(
            name="LogoutRequest",
            fields={"refresh": drf_serializers.CharField()},
        ),
        responses={
            205: inline_serializer(
                name="LogoutResponse",
                fields={"detail": drf_serializers.CharField()},
            )
        },
    )
    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return api_utils.detail_response("Refresh token is required.", status.HTTP_400_BAD_REQUEST)

        try:
            TokenService.blacklist_refresh(refresh)
        except ValueError as exc:
            return api_utils.detail_response(str(exc), status.HTTP_400_BAD_REQUEST)
        log_audit_event("auth_logout_succeeded", user_id=request.user.id)
        return api_utils.detail_response("Successfully logged out.", status.HTTP_205_RESET_CONTENT)


class UserAccessMixin:
    permission_classes = [IsAuthenticated, IsPlatformStaff]

    @staticmethod
    def _visible_users_for(user):
        queryset = User.objects.all().order_by("-date_joined", "-id")
        if user.role == "moderator":
            if not user.district_id:
                return queryset.none()
            queryset = queryset.filter(district_id=user.district_id)
        return queryset

    def get_target_user(self, pk):
        try:
            return self._visible_users_for(self.request.user).get(pk=pk)
        except User.DoesNotExist as exc:
            raise NotFound("User not found.") from exc


class CreatableRolesView(UserAccessMixin, APIView):
    """GET — roles the current user may assign when creating users (from CREATABLE_ROLES)."""

    @extend_schema(
        summary="Creatable staff roles",
        description="Returns value/label pairs for roles this user may assign. Source: CREATABLE_ROLES in authentication services.",
        responses={
            200: inline_serializer(
                name="CreatableRolesResponse",
                fields={
                    "roles": drf_serializers.ListField(
                        child=inline_serializer(
                            name="CreatableRoleOption",
                            fields={
                                "value": drf_serializers.CharField(),
                                "label": drf_serializers.CharField(),
                            },
                        )
                    )
                },
            )
        },
    )
    def get(self, request):
        roles = UserCreationService.get_creatable_role_options(request.user.role)
        return api_utils.data_response({"roles": roles}, status.HTTP_200_OK)


class UserCreateView(UserAccessMixin, APIView):
    @extend_schema(request=UserCreateSerializer, responses={201: UserListSerializer})
    def post(self, request):
        serializer = UserCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            user, temporary_password = UserCreationService.create_staff_user(
                creator=request.user,
                **serializer.validated_data,
            )
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc

        return api_utils.data_response(
            {
                "id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "phone_number": user.phone_number,
                "role": user.role,
                "created_at": user.date_joined,
                "sms_sent": bool(getattr(user, "_welcome_sms_sent", False)),
                "temporary_password": temporary_password,
                "password_delivery": "admin_display",
            },
            status.HTTP_201_CREATED,
        )


class UserListView(UserAccessMixin, generics.ListAPIView):
    serializer_class = UserListSerializer
    pagination_class = UlimiConnectCursorPagination
    ordering = ("-date_joined", "-id")

    @extend_schema(request=UserCreateSerializer, responses={201: UserListSerializer})
    def post(self, request):
        serializer = UserCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            user, temporary_password = UserCreationService.create_staff_user(
                creator=request.user,
                **serializer.validated_data,
            )
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc

        return api_utils.data_response(
            {
                "id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "phone_number": user.phone_number,
                "role": user.role,
                "created_at": user.date_joined,
                "sms_sent": bool(getattr(user, "_welcome_sms_sent", False)),
                "temporary_password": temporary_password,
                "password_delivery": "admin_display",
            },
            status.HTTP_201_CREATED,
        )

    def get_queryset(self):
        queryset = self._visible_users_for(self.request.user)
        role = str(self.request.query_params.get("role") or "").strip()
        if role:
            queryset = queryset.filter(role=role)

        is_active = str(self.request.query_params.get("is_active") or "").strip().lower()
        if is_active in {"true", "false"}:
            queryset = queryset.filter(is_active=is_active == "true")

        district_id = str(self.request.query_params.get("district_id") or "").strip()
        if district_id:
            queryset = queryset.filter(district_id=district_id)

        camp_id = str(self.request.query_params.get("camp_id") or "").strip()
        if camp_id:
            queryset = queryset.filter(camp_id=camp_id)

        search = str(self.request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone_number__icontains=search)
            )

        return queryset


class UserDetailView(UserAccessMixin, APIView):
    @extend_schema(responses={200: UserDetailSerializer})
    def get(self, request, pk):
        user = self.get_target_user(pk)
        return api_utils.data_response(UserDetailSerializer(user).data, status.HTTP_200_OK)

    @extend_schema(request=UserDetailSerializer, responses={200: UserDetailSerializer})
    def patch(self, request, pk):
        user = self.get_target_user(pk)
        if "role" in request.data:
            raise ValidationError({"role": "Role changes are not allowed via this endpoint."})

        serializer = UserDetailSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        district_id = validated.get("district_id", user.district_id)
        camp_id = validated.get("camp_id", user.camp_id)
        if request.user.role == "moderator":
            if not request.user.district_id:
                raise PermissionDenied("Your account is missing a district assignment.")
            if district_id and str(district_id) != str(request.user.district_id):
                raise PermissionDenied("You can only assign users within your own district.")
            district_id = request.user.district_id

        location_scope = UserCreationService.resolve_location_scope(camp_id=camp_id, district_id=district_id)
        UserCreationService.validate_required_locations(
            user.role,
            camp_id=location_scope["camp_id"],
            district_id=location_scope["district_id"],
        )

        for field in ["full_name", "phone_number", "is_active"]:
            if field in validated:
                setattr(user, field, validated[field])

        user.district_id = location_scope["district_id"]
        user.camp_id = location_scope["camp_id"]
        user.province = location_scope["province_name"]
        user.district = location_scope["district_name"]
        user.camp_extension = location_scope["camp_name"]
        user.save()
        log_audit_event("user_updated", actor_id=request.user.id, target_user_id=user.id)
        return api_utils.data_response(UserDetailSerializer(user).data, status.HTTP_200_OK)


class ResendWelcomeEmailView(UserAccessMixin, APIView):
    def post(self, request, pk):
        target_user = self.get_target_user(pk)
        try:
            temporary_password = UserCreationService.resend_welcome_email(target_user=target_user, requesting_user=request.user)
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc

        return api_utils.data_response(
            {
                "message": f"Default password reset for {target_user.full_name}.",
                "temporary_password": temporary_password,
                "password_delivery": "admin_display",
            },
            status.HTTP_200_OK,
        )


class ResetUserOTPView(UserAccessMixin, APIView):
    def post(self, request, pk):
        target_user = self.get_target_user(pk)
        otp_code = OTPService.generate_otp(target_user.phone_number)
        if target_user.role in SMS_OTP_ROLES:
            SMSService.send(target_user.phone_number, f"Your Ulimi Connect OTP is {otp_code}. Do not share this code with anyone.")
        elif target_user.email:
            EmailService.send(to_email=target_user.email, subject="Ulimi Connect OTP", body=f"Your Ulimi Connect OTP is {otp_code}. Do not share this code with anyone.")
        log_audit_event("auth_user_otp_reset_requested", actor_id=request.user.id, target_user_id=target_user.id)
        return api_utils.detail_response("OTP reset request sent.", status.HTTP_200_OK)


class UserBulkOperationsView(UserAccessMixin, APIView):
    """POST /api/v1/auth/users/bulk/ — deactivate, reset OTP, or resend welcome email for many users."""

    @staticmethod
    def _dispatch_reset_otp(request, target_user: User):
        otp_code = OTPService.generate_otp(target_user.phone_number)
        if target_user.role in SMS_OTP_ROLES:
            SMSService.send(
                target_user.phone_number,
                f"Your Ulimi Connect OTP is {otp_code}. Do not share this code with anyone.",
            )
        elif target_user.email:
            EmailService.send(
                to_email=target_user.email,
                subject="Ulimi Connect OTP",
                body=f"Your Ulimi Connect OTP is {otp_code}. Do not share this code with anyone.",
            )
        log_audit_event("auth_user_otp_reset_requested", actor_id=request.user.id, target_user_id=target_user.id)

    @extend_schema(
        summary="Bulk user operations",
        description="Apply deactivate, OTP reset, or welcome-email resend to up to 200 users visible to this manager.",
        request=UserBulkOperationsSerializer,
        responses={
            200: inline_serializer(
                name="UserBulkOperationsResponse",
                fields={
                    "operation": drf_serializers.CharField(),
                    "results": drf_serializers.ListField(
                        child=inline_serializer(
                            name="UserBulkOperationsResultRow",
                            fields={
                                "user_id": drf_serializers.UUIDField(),
                                "status": drf_serializers.ChoiceField(
                                    choices=["success", "not_found", "forbidden", "error"],
                                ),
                                "detail": drf_serializers.CharField(required=False, allow_blank=True, default=""),
                                "temporary_password": drf_serializers.CharField(
                                    required=False, allow_blank=True, allow_null=True, default=""
                                ),
                            },
                        ),
                    ),
                },
            )
        },
    )
    def post(self, request):
        body = UserBulkOperationsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        operation = body.validated_data["operation"]
        raw_ids = body.validated_data["user_ids"]
        reason = str(body.validated_data.get("reason") or "").strip()

        seen: set[str] = set()
        unique_ids: list[Any] = []
        for uid in raw_ids:
            sid = str(uid)
            if sid not in seen:
                seen.add(sid)
                unique_ids.append(uid)

        base_qs = self._visible_users_for(request.user)
        results: list[dict[str, Any]] = []

        for uid in unique_ids:
            row: dict[str, Any] = {"user_id": str(uid), "status": "success", "detail": "", "temporary_password": ""}
            try:
                target_user = base_qs.get(pk=uid)
            except User.DoesNotExist:
                results.append({"user_id": str(uid), "status": "not_found", "detail": "User not found.", "temporary_password": ""})
                continue
            try:
                if operation == "deactivate":
                    UserCreationService.deactivate_user(target_user=target_user, requesting_user=request.user, reason=reason)
                elif operation == "reset_otp":
                    self._dispatch_reset_otp(request, target_user)
                elif operation == "resend_email":
                    pwd = UserCreationService.resend_welcome_email(target_user=target_user, requesting_user=request.user)
                    row["temporary_password"] = pwd
                    row["detail"] = "password_delivery_admin_display"
            except PermissionError as exc:
                row["status"] = "forbidden"
                row["detail"] = str(exc)
            except DjangoValidationError as exc:
                row["status"] = "error"
                messages = getattr(exc, "message_dict", None) or getattr(exc, "messages", [])
                row["detail"] = str(messages)
            results.append(row)

        log_audit_event(
            "auth_users_bulk_operations",
            actor_id=request.user.id,
            detail=f"operation={operation},count={len(unique_ids)}",
        )
        return api_utils.data_response({"operation": operation, "results": results}, status.HTTP_200_OK)


class DeactivateUserView(UserAccessMixin, APIView):
    def post(self, request, pk):
        body = DeactivateUserSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        target_user = self.get_target_user(pk)
        try:
            UserCreationService.deactivate_user(
                target_user=target_user,
                requesting_user=request.user,
                reason=body.validated_data["reason"],
            )
        except PermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages) from exc

        return api_utils.data_response({"message": "User deactivated"}, status.HTTP_200_OK)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ChangePasswordSerializer, responses={200: TokenResponseSerializer})
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)

        user = request.user
        current_password = serializer.validated_data["current_password"]
        if not user.check_password(current_password):
            raise ValidationError({"current_password": "Current password is incorrect."})

        user.set_password(serializer.validated_data["new_password"])
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        TokenService.blacklist_user_tokens(user)
        tokens = TokenService.get_tokens_for_user(user)
        payload = {
            "access": tokens["access"],
            "refresh": tokens["refresh"],
            "user": user,
            "message": "Password changed successfully",
        }
        log_audit_event("auth_password_changed", user_id=user.id)
        return api_utils.data_response(TokenResponseSerializer(payload).data, status.HTTP_200_OK)


# ── Offline MFA Code Views ────────────────────────────────────────

class GenerateOfflineCodesView(APIView):
    """POST /api/v1/auth/offline-codes/generate/

    Generate pre-generated offline MFA codes for a farmer.
    Restricted to platform staff (moderator, system_admin).
    """

    permission_classes = [IsAuthenticated, IsPlatformStaff]
    throttle_scope = "auth"

    @extend_schema(
        request=inline_serializer(
            name="GenerateOfflineCodesRequest",
            fields={"user_id": drf_serializers.UUIDField()},
        ),
        responses={
            200: inline_serializer(
                name="GenerateOfflineCodesResponse",
                fields={
                    "codes": drf_serializers.ListField(child=drf_serializers.CharField()),
                    "count": drf_serializers.IntegerField(),
                },
            ),
        },
    )
    def post(self, request):
        user_id = request.data.get("user_id")
        if not user_id:
            raise ValidationError({"user_id": "This field is required."})

        user = User.objects.filter(id=user_id, is_active=True).first()
        if user is None:
            raise NotFound("User not found or inactive.")

        codes = OfflineCodeService.generate_codes(user)
        return api_utils.data_response({"codes": codes, "count": len(codes)})


class VerifyOfflineCodeView(APIView):
    """POST /api/v1/auth/offline-codes/verify/

    Verify a pre-generated offline MFA code and return JWT tokens.
    Public endpoint — no authentication required.
    """

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    @extend_schema(
        request=inline_serializer(
            name="VerifyOfflineCodeRequest",
            fields={
                "identifier": drf_serializers.CharField(),
                "code": drf_serializers.CharField(),
            },
        ),
        responses={
            200: inline_serializer(
                name="VerifyOfflineCodeResponse",
                fields={
                    "access": drf_serializers.CharField(),
                    "refresh": drf_serializers.CharField(),
                    "user": drf_serializers.DictField(),
                },
            ),
            400: inline_serializer(
                name="VerifyOfflineCodeError",
                fields={"error": drf_serializers.CharField()},
            ),
        },
    )
    def post(self, request):
        identifier = request.data.get("identifier")
        code = request.data.get("code")

        if not identifier or not code:
            raise ValidationError("identifier and code are required.")

        user = UserService.get_by_identifier(str(identifier))
        if user is None or not user.is_active:
            return api_utils.detail_response(
                "Invalid or inactive user.", status.HTTP_400_BAD_REQUEST
            )

        if OfflineCodeService.verify_code(user, str(code)):
            tokens = TokenService.get_tokens_for_user(user)
            return api_utils.data_response({
                **tokens,
                "user": UserSerializer(user).data,
            })

        return api_utils.detail_response(
            "Invalid or expired offline code.", status.HTTP_400_BAD_REQUEST
        )
