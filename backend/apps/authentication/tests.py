from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import ANY, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.farmers.models import Camp, District, Farmer, Province  # type: ignore
from apps.farmers.services import FarmerService
from apps.notifications.models import NotificationLog

from .permissions import (
    IsBuyer,
    IsCampExtensionOfficer,
    IsCooperativeLeader,
    IsExtensionOfficer,
    IsFarmer,
    IsFieldStaff,
    IsModerator,
    IsOwnerOrAdmin,
    IsPlatformStaff,
    IsSystemAdmin,
)
from .services import OTPExpiredError, OTPInvalidError, OTPMaxAttemptsError, OTPService
from .models import ROLE_CHOICES, UserPreference

User = get_user_model()


class AuthenticationTestMixin:
    def create_user(self, **overrides):
        payload = {
            "email": "user@example.com",
            "full_name": "Test User",
            "phone_number": "+260971234567",
            "role": "moderator",
            "password": "Str0ng!Pass123",
            "is_active": True,
        }
        payload.update(overrides)
        password = payload.pop("password")
        user = User.objects.create_user(password=password, **payload)
        return user

    def complete_otp_login(self, client, user, password: str = "Str0ng!Pass123"):
        """Password login now returns 403 OTP-required; obtain tokens via OTP request + verify."""
        with patch("apps.authentication.views.EmailService.send", return_value=None):
            r1 = client.post(
                "/api/v1/auth/otp/request/",
                {"identifier": user.email, "password": password},
                format="json",
            )
        self.assertEqual(r1.status_code, 200)
        otp = OTPService.generate_otp(user.phone_number)
        r2 = client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": user.email, "otp": otp},
            format="json",
        )
        self.assertEqual(r2.status_code, 200)
        return r2


class TestLoginView(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_login_success_returns_tokens_with_role(self):
        user = self.create_user(role="moderator", email="moderator@example.com")

        response = self.complete_otp_login(self.client, user)

        access = AccessToken(response.data["access"])
        self.assertEqual(access["role"], "moderator")

    @patch("apps.authentication.views.SMSService.send")
    def test_farmer_phone_password_and_otp_sign_in_keeps_uuid(self, mock_sms):
        user = self.create_user(email="phone-farmer@example.com", role="farmer")
        farmer = Farmer.objects.create(
            user=user, first_name="Test", last_name="Farmer", gender=Farmer.Gender.MALE,
            nrc_number="111111/11/1", phone_number=user.phone_number,
            province="Lusaka", district="Lusaka",
        )
        mock_sms.return_value = SimpleNamespace(status=NotificationLog.Status.SENT)
        request = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": "0971234567", "password": "Str0ng!Pass123"}, format="json",
        )
        self.assertEqual(request.status_code, 200)
        code = cache.get(f"auth:otp:{user.phone_number}")
        self.assertTrue(code)
        response = self.client.post(
            "/api/v1/auth/otp/verify/", {"identifier": user.phone_number, "otp": code}, format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(response.data["user"]["id"]), str(user.id))
        self.assertEqual(str(AccessToken(response.data["access"])["farmer_id"]), str(farmer.id))

    def test_farmer_phone_rejects_wrong_password(self):
        user = self.create_user(email="phone-farmer@example.com", role="farmer")
        Farmer.objects.create(
            user=user, first_name="Test", last_name="Farmer", gender=Farmer.Gender.MALE,
            nrc_number="111111/11/1", phone_number=user.phone_number,
            province="Lusaka", district="Lusaka",
        )
        response = self.client.post(
            "/api/v1/auth/otp/request/", {"identifier": user.phone_number, "password": "wrong"}, format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_farmer_cannot_sign_in_with_nrc(self):
        user = self.create_user(email="farmer@example.com", role="farmer")
        Farmer.objects.create(
            user=user,
            first_name="Test",
            last_name="Farmer",
            gender=Farmer.Gender.MALE,
            nrc_number="111111/11/1",
            phone_number=user.phone_number,
            province="Lusaka",
            district="Lusaka",
        )

        response = self.client.post(
            "/api/v1/auth/login/",
            {"identifier": "111111/11/1", "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        otp = OTPService.generate_otp(user.phone_number)
        for endpoint, payload in [
            ("otp/request", {"password": "Str0ng!Pass123"}),
            ("otp/verify", {"otp": otp}),
        ]:
            response = self.client.post(
                f"/api/v1/auth/{endpoint}/",
                {"identifier": "111111/11/1", **payload},
                format="json",
            )
            self.assertEqual(response.status_code, 401)

    def test_login_farmer_rejects_email_identifier(self):
        user = self.create_user(email="farmer-email@example.com", role="farmer")
        Farmer.objects.create(
            user=user,
            first_name="Test",
            last_name="Farmer",
            gender=Farmer.Gender.MALE,
            nrc_number="111111/11/1",
            phone_number=user.phone_number,
            province="Lusaka",
            district="Lusaka",
        )

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)


    def test_login_wrong_password_returns_401(self):
        user = self.create_user(email="wrongpass@example.com")

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "wrong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_login_increments_failed_attempts(self):
        user = self.create_user(email="attempts@example.com")

        self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "wrong-password"},
            format="json",
        )

        user.refresh_from_db()
        self.assertEqual(user.failed_login_attempts, 1)

    def test_login_locks_account_after_5_failures(self):
        user = self.create_user(email="lock@example.com")

        for _ in range(5):
            self.client.post(
                "/api/v1/auth/login/",
                {"email": user.email, "password": "wrong-password"},
                format="json",
            )

        user.refresh_from_db()
        self.assertEqual(user.failed_login_attempts, 5)
        self.assertIsNotNone(user.locked_until)
        self.assertGreater(user.locked_until, timezone.now())

    def test_login_locked_returns_423_with_retry_after_header(self):
        user = self.create_user(email="locked@example.com")
        user.locked_until = timezone.now() + timedelta(minutes=10)
        user.failed_login_attempts = 5
        user.save(update_fields=["locked_until", "failed_login_attempts"])

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 423)
        self.assertIn("Retry-After", response)

    def test_login_inactive_user_returns_401(self):
        user = self.create_user(email="inactive@example.com", is_active=False)

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    @patch("apps.authentication.views.log_audit_event")
    def test_login_success_emits_audit_log(self, mock_audit):
        user = self.create_user(role="moderator", email="moderator-audit@example.com")

        response = self.complete_otp_login(self.client, user)

        self.assertEqual(response.status_code, 200)
        events = [call.args[0] for call in mock_audit.call_args_list]
        self.assertIn("auth_otp_verified", events)

    @patch("apps.authentication.views.log_audit_event")
    def test_login_failure_emits_audit_log(self, mock_audit):
        user = self.create_user(email="wrongpass-audit@example.com")

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": user.email, "password": "wrong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        mock_audit.assert_called()


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestSessionAndPreferences(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = self.create_user(email="prefs@example.com")
        self.phone_number = "+260971111111"

    def test_me_returns_current_user(self):
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/v1/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["authenticated"])
        self.assertEqual(response.data["user"]["email"], self.user.email)

    def test_me_requires_authentication(self):
        response = self.client.get("/api/v1/auth/me/")

        self.assertEqual(response.status_code, 401)

    def test_preferences_get_creates_defaults(self):
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/v1/settings/user-preferences/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["language"], "en")
        self.assertEqual(response.data["timezone"], "Africa/Lusaka")
        self.assertTrue(UserPreference.objects.filter(user=self.user).exists())

    def test_preferences_patch_updates_supported_fields(self):
        self.client.force_authenticate(self.user)

        response = self.client.patch(
            "/api/v1/settings/user-preferences/",
            {"language": "bem", "timezone": "Africa/Lusaka", "sms_notifications": False},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["language"], "bem")
        self.assertFalse(response.data["sms_notifications"])

    def test_preferences_rejects_unsupported_language(self):
        self.client.force_authenticate(self.user)

        response = self.client.patch(
            "/api/v1/settings/user-preferences/",
            {"language": "fr"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_timezone_subresource_returns_and_updates_tz(self):
        self.client.force_authenticate(self.user)

        get_resp = self.client.get("/api/v1/settings/user-preferences/timezone/")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.data["timezone"], "Africa/Lusaka")

        patch_resp = self.client.patch(
            "/api/v1/settings/user-preferences/timezone/",
            {"timezone": "Africa/Harare"},
            format="json",
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.data["timezone"], "Africa/Harare")

    def test_timezone_subresource_rejects_invalid_timezone(self):
        self.client.force_authenticate(self.user)

        resp = self.client.patch(
            "/api/v1/settings/user-preferences/timezone/",
            {"timezone": "Not/AZone"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
    def test_generate_otp_stores_in_redis_with_ttl(self):
        with patch("apps.authentication.services.cache.set") as cache_set, patch(
            "apps.authentication.services.cache.delete"
        ):
            OTPService.generate_otp(self.phone_number)

        cache_set.assert_any_call(f"auth:otp:{self.phone_number}", ANY, timeout=600)
        cache_set.assert_any_call(
            f"auth:otp_last_sent:{self.phone_number}",
            ANY,
            timeout=OTPService.REQUEST_COOLDOWN_SECONDS,
        )

    def test_generate_otp_is_6_digits(self):
        otp = OTPService.generate_otp(self.phone_number)
        self.assertEqual(len(otp), 6)
        self.assertTrue(otp.isdigit())

    def test_verify_otp_correct_returns_true_and_deletes_key(self):
        otp = OTPService.generate_otp(self.phone_number)
        self.assertTrue(OTPService.verify_otp(self.phone_number, otp))
        self.assertIsNone(cache.get(f"auth:otp:{self.phone_number}"))

    def test_verify_otp_wrong_raises_otp_invalid_error(self):
        OTPService.generate_otp(self.phone_number)

        with self.assertRaises(OTPInvalidError):
            OTPService.verify_otp(self.phone_number, "000000")

    def test_verify_otp_expired_raises_otp_expired_error(self):
        OTPService.generate_otp(self.phone_number)
        cache.delete(f"auth:otp:{self.phone_number}")

        with self.assertRaises(OTPExpiredError):
            OTPService.verify_otp(self.phone_number, "000000")

    def test_verify_otp_6th_attempt_raises_max_attempts_error(self):
        OTPService.generate_otp(self.phone_number)

        for _ in range(5):
            try:
                OTPService.verify_otp(self.phone_number, "000000")
            except OTPInvalidError:
                pass

        with self.assertRaises(OTPMaxAttemptsError):
            OTPService.verify_otp(self.phone_number, "000000")


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestOTPVerifyView(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_otp_verify_accepts_forwarded_address_chain(self):
        user = self.create_user(email="proxy@example.com", phone_number="+260971111144")
        otp = OTPService.generate_otp(user.phone_number)
        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"phone_number": user.phone_number, "otp": otp},
            format="json",
            HTTP_X_FORWARDED_FOR="203.0.113.42, 192.0.2.10, 10.0.0.1",
        )
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "203.0.113.42")

    def test_otp_verify_falls_back_when_forwarded_address_is_invalid(self):
        user = self.create_user(email="bad-proxy@example.com", phone_number="+260971111145")
        otp = OTPService.generate_otp(user.phone_number)
        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"phone_number": user.phone_number, "otp": otp},
            format="json",
            HTTP_X_FORWARDED_FOR="invalid, 192.0.2.10",
            REMOTE_ADDR="127.0.0.1",
        )
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "127.0.0.1")

    def test_otp_verify_locked_user_returns_423(self):
        user = self.create_user(email="otp-locked@example.com", phone_number="+260971111199")
        user.locked_until = timezone.now() + timedelta(minutes=5)
        user.save(update_fields=["locked_until"])
        otp = OTPService.generate_otp(user.phone_number)

        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"phone_number": user.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 423)

    def test_otp_verify_inactive_user_returns_401(self):
        user = self.create_user(email="otp-inactive@example.com", phone_number="+260971111188", is_active=False)
        otp = OTPService.generate_otp(user.phone_number)

        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"phone_number": user.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    @patch("apps.authentication.views.log_audit_event")
    def test_otp_verify_success_emits_audit_log(self, mock_audit):
        user = self.create_user(email="otp-success@example.com", phone_number="+260971111166")
        otp = OTPService.generate_otp(user.phone_number)

        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"phone_number": user.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        mock_audit.assert_called()

    def test_farmer_otp_verify_returns_must_change_password_flag(self):
        user = self.create_user(
            email="otp-farmer@example.com",
            phone_number="+260971111167",
            role="farmer",
            must_change_password=True,
        )
        Farmer.objects.create(
            user=user,
            first_name="Otp",
            last_name="Farmer",
            gender=Farmer.Gender.MALE,
            nrc_number="222222/22/2",
            phone_number=user.phone_number,
            province="Lusaka",
            district="Lusaka",
        )
        otp = OTPService.generate_otp(user.phone_number)

        response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": user.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["must_change_password"])
        self.assertEqual(response.data["user"]["must_change_password"], True)


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestBuyerSignIn(TestCase, AuthenticationTestMixin):
    """Buyers register with a phone number only, so their codes travel by SMS."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.buyer = self.create_user(email=None, phone_number="+260971111201", role="buyer")

    @patch("apps.authentication.views.EmailService.send")
    @patch("apps.authentication.views.SMSService.send")
    def test_buyer_signs_in_with_phone_password_and_sms_code(self, mock_sms, mock_email):
        self.assertEqual(self.buyer.email, "260971111201@ulimiconnect.local")

        request_response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.buyer.phone_number, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(request_response.status_code, 200)
        otp = cache.get(f"auth:otp:{self.buyer.phone_number}")
        mock_sms.assert_called_once()
        self.assertEqual(mock_sms.call_args.args[0], self.buyer.phone_number)
        self.assertIn(otp, mock_sms.call_args.args[1])
        mock_email.assert_not_called()

        verify_response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": self.buyer.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(verify_response.status_code, 200)
        self.assertEqual(AccessToken(verify_response.data["access"])["role"], "buyer")

    @patch("apps.authentication.views.SMSService.send")
    def test_login_code_request_reports_sms_delivery_failure(self, mock_sms):
        mock_sms.return_value = SimpleNamespace(
            status=NotificationLog.Status.FAILED,
            provider_response={"error": "gateway unavailable"},
        )

        response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.buyer.phone_number, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.data["detail"],
            "Failed to send verification code. Please try again.",
        )

    @patch("apps.authentication.views.EmailService.send")
    @patch("apps.authentication.views.SMSService.send")
    def test_buyer_password_reset_code_is_sent_by_sms(self, mock_sms, mock_email):
        response = self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"identifier": self.buyer.phone_number},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        reset_code = cache.get(f"auth:pwreset_otp:{self.buyer.phone_number}")
        mock_sms.assert_called_once()
        self.assertEqual(mock_sms.call_args.args[0], self.buyer.phone_number)
        self.assertIn(reset_code, mock_sms.call_args.args[1])
        mock_email.assert_not_called()

    @patch("apps.authentication.views.EmailService.send")
    @patch("apps.authentication.views.SMSService.send")
    def test_admin_otp_reset_for_buyer_is_sent_by_sms(self, mock_sms, mock_email):
        admin = self.create_user(
            email="otp-admin@example.com",
            phone_number="+260971111203",
            role="system_admin",
        )
        self.client.force_authenticate(admin)

        single_response = self.client.post(f"/api/v1/auth/users/{self.buyer.id}/reset-otp/", format="json")
        bulk_response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {"operation": "reset_otp", "user_ids": [str(self.buyer.id)]},
            format="json",
        )

        self.assertEqual(single_response.status_code, 200)
        self.assertEqual(bulk_response.data["results"][0]["status"], "success")
        self.assertEqual(mock_sms.call_count, 2)
        self.assertEqual(
            {call.args[0] for call in mock_sms.call_args_list},
            {self.buyer.phone_number},
        )
        mock_email.assert_not_called()

    @patch("apps.authentication.views.EmailService.send")
    @patch("apps.authentication.views.SMSService.send")
    def test_staff_login_code_is_still_sent_by_email(self, mock_sms, mock_email):
        moderator = self.create_user(
            email="code-by-email@example.com",
            phone_number="+260971111202",
            role="moderator",
        )

        response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": moderator.email, "password": "Str0ng!Pass123"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        mock_email.assert_called_once()
        self.assertEqual(mock_email.call_args.kwargs["to_email"], moderator.email)
        mock_sms.assert_not_called()


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestPublicFarmerSignup(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.phone_number = "+260971111133"

    def signup_payload(self, **overrides):
        payload = {
            "phone_number": self.phone_number,
            "first_name": "Mary",
            "last_name": "Banda",
            "gender": "F",
            "date_of_birth": "1994-01-15",
            "nrc_number": "654321/12/1",
            "province": "Lusaka",
            "district": "Kafue",
            "camp_extension": "Kafue Central",
            "village": "Shikoswe",
            "ward": "Ward 7",
            "farming_type": "EMERGING",
            "total_land_hectares": "4.50",
            "cultivated_hectares": "3.25",
            "primary_crop": "Maize",
            "secondary_crops": ["Groundnuts", "Soybeans"],
            "email": "mary.banda@example.com",
            "payout_method": "mobile_money",
            "mobile_money_number": self.phone_number,
            "bank_name": "",
            "bank_account_number": "",
        }
        payload.update(overrides)
        return payload

    def test_signup_requires_verified_phone(self):
        response = self.client.post("/api/v1/auth/farmer-signup/", self.signup_payload(), format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["message"], "Phone number must be verified with OTP before registration.")

    def test_signup_otp_request_verify_and_register_farmer(self):
        request_response = self.client.post(
            "/api/v1/auth/signup/otp/request/",
            {"phone_number": self.phone_number},
            format="json",
        )
        self.assertEqual(request_response.status_code, 200)

        otp = OTPService.generate_otp(self.phone_number)
        verify_response = self.client.post(
            "/api/v1/auth/signup/otp/verify/",
            {"phone_number": self.phone_number, "otp": otp},
            format="json",
        )
        self.assertEqual(verify_response.status_code, 200)

        signup_response = self.client.post("/api/v1/auth/farmer-signup/", self.signup_payload(), format="json")
        self.assertEqual(signup_response.status_code, 201)

        user = User.objects.get(phone_number=self.phone_number)
        farmer = Farmer.objects.get(user=user)
        self.assertEqual(user.email, "mary.banda@example.com")
        self.assertEqual(farmer.first_name, "Mary")
        self.assertEqual(farmer.mobile_money_number, self.phone_number)
        self.assertEqual(farmer.secondary_crops, ["Groundnuts", "Soybeans"])
        self.assertFalse(farmer.is_verified)

    def test_signup_password_is_used_for_phone_otp_sign_in(self):
        custom_password = "FarmerPass123"

        request_response = self.client.post(
            "/api/v1/auth/signup/otp/request/",
            {
                "phone_number": self.phone_number,
                "password": custom_password,
                "confirm_password": custom_password,
            },
            format="json",
        )
        self.assertEqual(request_response.status_code, 200)

        otp = OTPService.generate_otp(self.phone_number)
        verify_response = self.client.post(
            "/api/v1/auth/signup/otp/verify/",
            {"phone_number": self.phone_number, "otp": otp},
            format="json",
        )
        self.assertEqual(verify_response.status_code, 200)

        signup_response = self.client.post("/api/v1/auth/farmer-signup/", self.signup_payload(), format="json")
        self.assertEqual(signup_response.status_code, 201)

        otp_request_response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.phone_number, "password": custom_password},
            format="json",
        )

        self.assertEqual(otp_request_response.status_code, 200)

    def test_signup_rejects_duplicate_phone_number(self):
        self.create_user(email="existing@example.com", phone_number=self.phone_number)
        OTPService.mark_signup_phone_verified(self.phone_number)

        response = self.client.post("/api/v1/auth/farmer-signup/", self.signup_payload(email="new@example.com"), format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["message"], "An account with this phone number already exists.")

    def test_registration_locations_returns_hierarchy(self):
        province = Province.objects.create(name="Lusaka", code="LS")
        district = District.objects.create(name="Kafue", province=province, code="LSK-KAF")
        Camp.objects.create(
            name="Kafue Central",
            district=district,
            camp_code="KAF-CENTRAL",
        )

        response = self.client.get("/api/v1/auth/registration-locations/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["towns_available"])
        self.assertEqual(response.data["provinces"][0]["value"], "Lusaka")
        self.assertEqual(response.data["provinces"][0]["districts"][0]["value"], "Kafue")
        self.assertEqual(response.data["provinces"][0]["districts"][0]["camps"][0]["campName"], "Kafue Central")

    def test_nrc_upload_url_works_with_local_media_fallback(self):
        response = self.client.get("/api/v1/auth/nrc-upload-url/?side=front")
        self.assertEqual(response.status_code, 200)
        self.assertIn("upload_url", response.data)
        self.assertTrue(response.data["key"].endswith("_front.jpg"))

    def test_signup_with_biometrics_leading_zero_phone_and_fallback_password(self):
        province = Province.objects.create(name="Copperbelt", code="CB")
        district = District.objects.create(name="Luanshya", province=province, code="LUA")
        camp = Camp.objects.create(name="Luanshya East Camp", district=district, camp_code="CO-017-E")

        OTPService.mark_signup_phone_verified(self.phone_number)
        # Simulate expired cached signup password while client sends password in payload
        OTPService.clear_signup_password(self.phone_number)

        leading_zero_phone = f"+2600{self.phone_number[4:]}"
        payload = self.signup_payload(
            phone_number=leading_zero_phone,
            mobile_money_number=leading_zero_phone,
            province_id=str(province.id),
            province="Copperbelt",
            district_id=str(district.id),
            district="Luanshya",
            camp_id=str(camp.id),
            camp_extension="Luanshya East Camp",
            password="FarmerPass123",
            biometric_verification={
                "status": "SELF_ENROLLED_PENDING_HANDSHAKE",
                "template_source": "mobile_live_camera",
                "capture_method": "live_camera",
                "liveness_check": "camera_stream_capture",
                "face_template": [0.02] * 512,
                "face_template_dimensions": 512,
                "nrc_front_image_uploaded": False,
                "nrc_back_image_uploaded": False,
            },
        )
        response = self.client.post("/api/v1/auth/farmer-signup/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["farmer_id_display"].startswith("UC-LUA-"))

    def test_signup_rejects_overlong_normalized_phone_with_400_not_500(self):
        response = self.client.post(
            "/api/v1/auth/farmer-signup/",
            self.signup_payload(phone_number="0260973586757"),
            format="json",
        )
        self.assertEqual(response.status_code, 400)


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestFarmerProvisioningAuthFlow(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.province = Province.objects.create(name="Lusaka", code="LS")
        self.district = District.objects.create(name="Kafue", province=self.province, code="LSK-KAF")
        self.camp = Camp.objects.create(name="Kafue Central", district=self.district, camp_code="KAF-CENTRAL")
        self.moderator = self.create_user(
            email="moderator@example.com",
            phone_number="+260971555001",
            role="moderator",
            district_id=self.district.id,
        )
        self.farmer = Farmer.objects.create(
            first_name="Mary",
            last_name="Banda",
            gender=Farmer.Gender.FEMALE,
            nrc_number="333333/33/3",
            phone_number="+260971555002",
            province="Lusaka",
            district="Kafue",
            camp_extension="Kafue Central",
            camp=self.camp,
        )

    @patch("apps.farmers.services.SMSService.send")
    def test_verified_farmer_receives_temp_password_and_logs_in_with_phone(self, mock_sms):
        with self.captureOnCommitCallbacks(execute=True):
            verified_farmer = FarmerService.verify_farmer(self.farmer.id, self.moderator)
        self.assertIsNotNone(verified_farmer.user)
        farmer_user = User.objects.get(pk=verified_farmer.user_id)

        self.assertTrue(farmer_user.must_change_password)
        self.assertEqual(farmer_user.email, "260971555002@farmer.ulimiconnect.internal")
        self.assertTrue(mock_sms.called)
        sms_message = mock_sms.call_args.args[1]
        self.assertIn("Your Ulimi Connect registration has been verified", sms_message)
        self.assertRegex(sms_message, r"Your USSD PIN is \d{4}\.")
        self.assertNotIn(self.farmer.nrc_number, sms_message)
        self.assertIn("registered phone number", sms_message)
        self.assertIn("temporary password UlimiConnect@123", sms_message)

        otp_request_response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": self.farmer.phone_number, "password": "UlimiConnect@123"},
            format="json",
        )

        self.assertEqual(otp_request_response.status_code, 200)

        otp = OTPService.generate_otp(self.farmer.phone_number)
        otp_verify_response = self.client.post(
            "/api/v1/auth/otp/verify/",
            {"identifier": self.farmer.phone_number, "otp": otp},
            format="json",
        )

        self.assertEqual(otp_verify_response.status_code, 200)
        self.assertTrue(otp_verify_response.data["must_change_password"])


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestAuthenticationThrottling(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = self.create_user(email="otp-throttle@example.com", phone_number="+260971111177")

    def test_otp_request_accepts_repeated_valid_requests(self):
        payload = {"phone_number": self.user.phone_number}

        last_response = None
        for _ in range(11):
            last_response = self.client.post("/api/v1/auth/otp/request/", payload, format="json")

        assert last_response is not None
        self.assertEqual(last_response.status_code, 200)
        self.assertEqual(last_response.data["detail"], "OTP sent successfully.")


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestAuthenticationAuditAndLogout(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = self.create_user(email="logout@example.com", phone_number="+260971111144")

    @patch("apps.authentication.views.log_audit_event")
    def test_otp_request_emits_audit_log(self, mock_audit):
        response = self.client.post(
            "/api/v1/auth/otp/request/",
            {"phone_number": self.user.phone_number},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        mock_audit.assert_called()

    @patch("apps.authentication.views.log_audit_event")
    def test_logout_emits_audit_log(self, mock_audit):
        refresh = str(RefreshToken.for_user(self.user))
        self.client.force_authenticate(self.user)

        response = self.client.post("/api/v1/auth/logout/", {"refresh": refresh}, format="json")

        self.assertEqual(response.status_code, 205)
        mock_audit.assert_called()


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestPasswordReset(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_password_reset_request_unknown_identifier_returns_generic_message(self):
        with patch("apps.authentication.views.EmailService.send") as mock_email:
            r = self.client.post(
                "/api/v1/auth/password-reset/request/",
                {"identifier": "does-not-exist@example.com"},
                format="json",
            )
        self.assertEqual(r.status_code, 200)
        self.assertIn("account exists", r.data["detail"].lower())
        mock_email.assert_not_called()

    @patch("apps.authentication.views.EmailService.send", return_value=None)
    def test_password_reset_request_and_confirm_returns_tokens(self, _mock_email):
        user = self.create_user(email="pwreset@example.com", phone_number="+260971111199")
        r1 = self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"identifier": user.email},
            format="json",
        )
        self.assertEqual(r1.status_code, 200)
        otp = cache.get(f"auth:pwreset_otp:{user.phone_number}")
        self.assertIsNotNone(otp)

        new_pw = "Zz!newpass4567"
        r2 = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "identifier": user.email,
                "otp": otp,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
            format="json",
        )
        self.assertEqual(r2.status_code, 200, r2.data)
        self.assertIn("access", r2.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password(new_pw))
        self.assertFalse(user.must_change_password)

    @patch("apps.authentication.views.EmailService.send", return_value=None)
    def test_password_reset_verify_returns_reset_token_and_confirm_accepts_frontend_payload(self, _mock_email):
        user = self.create_user(email="pwreset-frontend@example.com", phone_number="+260971111188")
        request_response = self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"identifier": user.email},
            format="json",
        )
        self.assertEqual(request_response.status_code, 200)
        otp = cache.get(f"auth:pwreset_otp:{user.phone_number}")
        self.assertIsNotNone(otp)

        verify_response = self.client.post(
            "/api/v1/auth/password-reset/verify/",
            {
                "identifier": user.email,
                "otp": otp,
            },
            format="json",
        )
        self.assertEqual(verify_response.status_code, 200, verify_response.data)
        self.assertIn("reset_token", verify_response.data)

        confirm_response = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "identifier": user.email,
                "otp": otp,
                "reset_token": verify_response.data["reset_token"],
                "password": "Zz!newpass4567",
                "confirm_password": "Zz!newpass4567",
            },
            format="json",
        )
        self.assertEqual(confirm_response.status_code, 200, confirm_response.data)
        self.assertIn("access", confirm_response.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Zz!newpass4567"))

    @patch("apps.authentication.views.EmailService.send", return_value=None)
    def test_password_reset_confirm_rejects_login_otp(self, _mock_email):
        user = self.create_user(email="pwreset2@example.com", phone_number="+260971111198")
        self.client.post(
            "/api/v1/auth/otp/request/",
            {"identifier": user.email},
            format="json",
        )
        login_otp = cache.get(f"auth:otp:{user.phone_number}")
        self.assertIsNotNone(login_otp)

        r = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "identifier": user.email,
                "otp": login_otp,
                "new_password": "Zz!newpass4567",
                "confirm_password": "Zz!newpass4567",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        # Login OTP lives in a different cache key than password-reset OTP; confirm therefore sees no reset code.
        self.assertEqual(r.data["detail"], "OTP expired.")

    @patch("apps.authentication.views.EmailService.send", return_value=None)
    def test_password_reset_confirm_invalid_otp(self, _mock_email):
        user = self.create_user(email="pwreset3@example.com", phone_number="+260971111197")
        self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"identifier": user.email},
            format="json",
        )

        r = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "identifier": user.email,
                "otp": "000000",
                "new_password": "Zz!newpass4567",
                "confirm_password": "Zz!newpass4567",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 400)


class TestAdminUserViewSet(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin_user = self.create_user(
            email="sysadmin@example.com",
            phone_number="+260971000001",
            role="system_admin",
        )
        self.client.force_authenticate(self.admin_user)

    def test_system_admin_can_list_users(self):
        self.create_user(email="listed@example.com", phone_number="+260971000002", role="moderator")

        response = self.client.get("/api/v1/auth/users/")

        self.assertEqual(response.status_code, 200)
        listed_emails = {row["email"] for row in response.data["results"]}
        self.assertEqual(listed_emails, {"sysadmin@example.com", "listed@example.com"})

    def test_system_admin_can_create_user(self):
        response = self.client.post(
            "/api/v1/auth/users/",
            {
                "email": "new-user@example.com",
                "full_name": "New User",
                "phone_number": "+260971000003",
                "role": "camp_extension_officer",
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["email"], "new-user@example.com")

    def test_system_admin_can_reset_user_otp(self):
        target = self.create_user(email="otp-reset@example.com", phone_number="+260971000004", role="moderator")

        response = self.client.post(f"/api/v1/auth/users/{target.id}/reset-otp/", format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["detail"], "OTP reset request sent.")

    def test_bulk_deactivate_staff_users(self):
        target = self.create_user(email="bulk-deactivate@example.com", phone_number="+260971000020", role="moderator")

        response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {"operation": "deactivate", "reason": "Offboarding batch", "user_ids": [str(target.id)]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["operation"], "deactivate")
        self.assertEqual(response.data["results"][0]["status"], "success")
        target.refresh_from_db()
        self.assertFalse(target.is_active)

    def test_bulk_deactivate_forbidden_for_self(self):
        response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {"operation": "deactivate", "reason": "x", "user_ids": [str(self.admin_user.id)]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "forbidden")

    def test_bulk_reports_not_found_ids(self):
        missing_id = uuid4()
        response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {"operation": "reset_otp", "user_ids": [str(missing_id)]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "not_found")

    def test_bulk_requires_reason_for_deactivate_operation(self):
        target = self.create_user(email="bulk-no-reason@example.com", phone_number="+260971000021", role="moderator")

        response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {"operation": "deactivate", "user_ids": [str(target.id)], "reason": ""},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_logout_rejects_access_token(self):
        access = str(AccessToken.for_user(self.admin_user))
        self.client.force_authenticate(self.admin_user)

        response = self.client.post("/api/v1/auth/logout/", {"refresh": access}, format="json")

        self.assertEqual(response.status_code, 400)


class TestModeratorUserManagement(TestCase, AuthenticationTestMixin):
    """Moderators are district-scoped: they manage field staff in their own district only."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        province = Province.objects.create(name="Lusaka", code="LS")
        self.district = District.objects.create(name="Kafue", province=province, code="LSK-KAF")
        self.camp = Camp.objects.create(name="Kafue Central", district=self.district, camp_code="KAF-CENTRAL")
        self.other_district = District.objects.create(name="Chongwe", province=province, code="LSK-CHO")
        self.other_camp = Camp.objects.create(
            name="Chongwe East", district=self.other_district, camp_code="CHO-EAST"
        )
        self.moderator = self.create_user(
            email="district-moderator@example.com",
            phone_number="+260971000101",
            role="moderator",
            district_id=self.district.id,
        )
        self.client.force_authenticate(self.moderator)

    def officer_payload(self, **overrides):
        payload = {
            "email": "new-officer@example.com",
            "full_name": "New Officer",
            "phone_number": "+260971000102",
            "role": "camp_extension_officer",
            "camp_id": str(self.camp.id),
        }
        payload.update(overrides)
        return payload

    def test_moderator_creatable_roles_are_district_field_staff(self):
        response = self.client.get("/api/v1/auth/users/creatable-roles/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [role["value"] for role in response.data["roles"]],
            ["camp_extension_officer", "farmer_cooperative_leader"],
        )

    def test_moderator_creates_extension_officer_in_own_district(self):
        response = self.client.post("/api/v1/auth/users/", self.officer_payload(), format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["temporary_password"], "UlimiConnect@123")
        created = User.objects.get(email="new-officer@example.com")
        self.assertEqual(created.role, "camp_extension_officer")
        self.assertEqual(created.district_id, self.district.id)
        self.assertEqual(created.camp_id, self.camp.id)
        self.assertEqual(created.created_by, self.moderator)
        self.assertTrue(created.must_change_password)

    def test_moderator_cannot_create_user_in_another_district(self):
        response = self.client.post(
            "/api/v1/auth/users/",
            self.officer_payload(
                camp_id=str(self.other_camp.id),
                district_id=str(self.other_district.id),
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["error"]["message"],
            "You can only create users in your own district.",
        )
        self.assertFalse(User.objects.filter(email="new-officer@example.com").exists())

    def test_moderator_cannot_create_roles_outside_field_staff(self):
        for role, expected_status in (("moderator", 400), ("system_admin", 400), ("buyer", 403)):
            with self.subTest(role=role):
                response = self.client.post(
                    "/api/v1/auth/users/",
                    self.officer_payload(role=role),
                    format="json",
                )

                self.assertEqual(response.status_code, expected_status)

        self.assertFalse(User.objects.filter(email="new-officer@example.com").exists())

    def test_moderator_only_sees_and_manages_users_in_own_district(self):
        own_officer = self.create_user(
            email="own-officer@example.com",
            phone_number="+260971000103",
            role="camp_extension_officer",
            district_id=self.district.id,
            camp_id=self.camp.id,
        )
        other_officer = self.create_user(
            email="other-officer@example.com",
            phone_number="+260971000104",
            role="camp_extension_officer",
            district_id=self.other_district.id,
            camp_id=self.other_camp.id,
        )

        list_response = self.client.get("/api/v1/auth/users/")

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(
            {row["email"] for row in list_response.data["results"]},
            {self.moderator.email, own_officer.email},
        )

        bulk_response = self.client.post(
            "/api/v1/auth/users/bulk/",
            {
                "operation": "deactivate",
                "reason": "Left the district",
                "user_ids": [str(own_officer.id), str(other_officer.id)],
            },
            format="json",
        )

        self.assertEqual(bulk_response.status_code, 200)
        self.assertEqual(
            {row["user_id"]: row["status"] for row in bulk_response.data["results"]},
            {str(own_officer.id): "success", str(other_officer.id): "not_found"},
        )
        own_officer.refresh_from_db()
        other_officer.refresh_from_db()
        self.assertFalse(own_officer.is_active)
        self.assertTrue(other_officer.is_active)


class TestAuthenticatedClientJourney(TestCase, AuthenticationTestMixin):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = self.create_user(
            email="journey@example.com",
            phone_number="+260971111155",
            role="moderator",
        )

    def test_login_access_protected_endpoint_and_logout(self):
        login_response = self.complete_otp_login(self.client, self.user)

        self.assertEqual(login_response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}")

        protected_response = self.client.get("/api/v1/farmers/")
        self.assertEqual(protected_response.status_code, 200)

        logout_response = self.client.post(
            "/api/v1/auth/logout/",
            {"refresh": login_response.data["refresh"]},
            format="json",
        )
        self.assertEqual(logout_response.status_code, 205)


@override_settings(ALLOW_ANY_OTP_IN_DEBUG=False)
class TestOTPReissueProtection(TestCase, AuthenticationTestMixin):
    def test_generate_otp_does_not_reset_attempt_counter_on_reissue(self):
        user = self.create_user(email="otp-reissue@example.com", phone_number="+260971111122")
        OTPService.generate_otp(user.phone_number)

        for _ in range(5):
            try:
                OTPService.verify_otp(user.phone_number, "000000")
            except OTPInvalidError:
                pass

        OTPService.generate_otp(user.phone_number)

        with self.assertRaises(OTPMaxAttemptsError):
            OTPService.verify_otp(user.phone_number, "000000")


class TestPermissions(TestCase, AuthenticationTestMixin):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.request = self.factory.get("/")
        self.all_permissions = [
            IsSystemAdmin,
            IsPlatformStaff,
            IsModerator,
            IsCampExtensionOfficer,
            IsExtensionOfficer,
            IsFieldStaff,
            IsFarmer,
            IsCooperativeLeader,
            IsBuyer,
        ]

    def test_farmer_role_passes_is_farmer(self):
        self.request.user = self.create_user(email="farmer-role@example.com", role="farmer")
        self.assertTrue(IsFarmer().has_permission(self.request, None))

    def test_farmer_role_denied_by_is_platform_staff(self):
        self.request.user = self.create_user(email="farmer-denied@example.com", role="farmer")
        self.assertFalse(IsPlatformStaff().has_permission(self.request, None))

    def test_each_role_passes_only_its_permission_classes(self):
        field_staff = {"camp_extension_officer", "moderator", "system_admin"}
        allowed_roles = {
            IsSystemAdmin: {"system_admin"},
            IsPlatformStaff: {"moderator", "system_admin"},
            IsModerator: {"moderator", "system_admin"},
            IsCampExtensionOfficer: field_staff,
            IsExtensionOfficer: field_staff,
            IsFieldStaff: field_staff,
            IsFarmer: {"farmer", "farmer_cooperative_leader", "system_admin"},
            IsCooperativeLeader: {"farmer_cooperative_leader", "system_admin"},
            IsBuyer: {"buyer", "system_admin"},
        }
        self.assertEqual(set(allowed_roles), set(self.all_permissions))
        roles = [value for value, _label in ROLE_CHOICES]
        self.assertEqual(
            sorted(roles),
            [
                "buyer",
                "camp_extension_officer",
                "driver",
                "farmer",
                "farmer_cooperative_leader",
                "moderator",
                "system_admin",
            ],
        )

        for index, role in enumerate(roles):
            self.request.user = self.create_user(
                email=f"{role}@example.com",
                phone_number=f"+26097333000{index}",
                role=role,
            )
            for permission_class, permitted in allowed_roles.items():
                with self.subTest(role=role, permission_class=permission_class.__name__):
                    self.assertEqual(
                        permission_class().has_permission(self.request, None),
                        role in permitted,
                    )

    def test_ceo_passes_is_camp_extension_officer(self):
        self.request.user = self.create_user(email="ceo@example.com", role="camp_extension_officer")
        self.assertTrue(IsCampExtensionOfficer().has_permission(self.request, None))

    def test_system_admin_passes_all_permission_classes(self):
        self.request.user = self.create_user(email="admin@example.com", role="system_admin")

        for permission_class in self.all_permissions:
            with self.subTest(permission_class=permission_class.__name__):
                self.assertTrue(permission_class().has_permission(self.request, None))

    def test_unauthenticated_denied_by_all_permissions(self):
        self.request.user = AnonymousUser()

        for permission_class in self.all_permissions:
            with self.subTest(permission_class=permission_class.__name__):
                self.assertFalse(permission_class().has_permission(self.request, None))

    def test_inactive_user_denied_by_all_permissions(self):
        self.request.user = self.create_user(email="inactive-role@example.com", is_active=False)

        for permission_class in self.all_permissions:
            with self.subTest(permission_class=permission_class.__name__):
                self.assertFalse(permission_class().has_permission(self.request, None))

    def test_owner_or_admin_passes_for_object_owner(self):
        owner = self.create_user(email="owner@example.com", role="farmer")
        self.request.user = owner

        obj = SimpleNamespace(farmer=SimpleNamespace(user=owner))
        self.assertTrue(IsOwnerOrAdmin().has_object_permission(self.request, None, obj))

    def test_owner_or_admin_denied_for_other_farmer(self):
        owner = self.create_user(email="owner-2@example.com", role="farmer")
        other = self.create_user(email="other@example.com", role="farmer", phone_number="+260972222222")
        self.request.user = other

        obj = SimpleNamespace(farmer=SimpleNamespace(user=owner))
        self.assertFalse(IsOwnerOrAdmin().has_object_permission(self.request, None, obj))


@override_settings(GOOGLE_OAUTH_CLIENT_IDS=("web-client-123.apps.googleusercontent.com",))
class TestGoogleOAuthView(TestCase, AuthenticationTestMixin):
    _FAKE_ID_TOKEN = "eyJhbGciOiJIUzI1NiJ9." + ("x" * 80)

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    @patch("apps.authentication.views.verify_google_id_token")
    def test_google_creates_user(self, mock_verify):
        mock_verify.return_value = {
            "sub": "google-sub-abc",
            "email": "newgoogle@example.com",
            "email_verified": True,
            "name": "Google User",
        }
        r = self.client.post("/api/v1/auth/google/", {"id_token": self._FAKE_ID_TOKEN}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)
        user = User.objects.get(email="newgoogle@example.com")
        self.assertEqual(user.google_sub, "google-sub-abc")
        self.assertEqual(user.role, "farmer")

    @patch("apps.authentication.views.verify_google_id_token")
    def test_google_links_existing_user_by_email(self, mock_verify):
        user = self.create_user(email="existing@example.com", phone_number="+260973333333")
        self.assertIsNone(user.google_sub)
        mock_verify.return_value = {
            "sub": "google-sub-xyz",
            "email": "existing@example.com",
            "email_verified": True,
            "name": "Existing",
        }
        r = self.client.post("/api/v1/auth/google/", {"id_token": self._FAKE_ID_TOKEN}, format="json")
        self.assertEqual(r.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.google_sub, "google-sub-xyz")

    def test_google_not_configured_returns_503(self):
        with override_settings(GOOGLE_OAUTH_CLIENT_IDS=()):
            r = self.client.post("/api/v1/auth/google/", {"id_token": self._FAKE_ID_TOKEN}, format="json")
            self.assertEqual(r.status_code, 503)

    @patch("apps.authentication.views.verify_google_id_token")
    def test_google_invalid_token_returns_401(self, mock_verify):
        mock_verify.return_value = None
        r = self.client.post("/api/v1/auth/google/", {"id_token": self._FAKE_ID_TOKEN}, format="json")
        self.assertEqual(r.status_code, 401)

    @patch("apps.authentication.views.verify_google_id_token")
    def test_google_unverified_email_returns_400(self, mock_verify):
        mock_verify.return_value = {
            "sub": "sub",
            "email": "a@b.com",
            "email_verified": False,
        }
        r = self.client.post("/api/v1/auth/google/", {"id_token": self._FAKE_ID_TOKEN}, format="json")
        self.assertEqual(r.status_code, 400)
