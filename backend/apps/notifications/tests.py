"""Tests for notifications module."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient

from apps.notifications.models import NotificationLog
from apps.notifications.services import EmailService, SMSService

User = get_user_model()


class NotificationServiceTestCase(TestCase):
    def setUp(self):
        from apps.notifications import services

        services._africastalking_initialized = False

    @override_settings(SMS_GATEWAY_URL="", SMS_GATEWAY_API_KEY="")
    def test_sms_send_no_gateway(self):
        log = SMSService.send("+260970000001", "Test message")
        self.assertEqual(log.status, NotificationLog.Status.SKIPPED)
        self.assertEqual(log.channel, NotificationLog.Channel.SMS)

    @override_settings(
        SMS_GATEWAY_URL="",
        SMS_GATEWAY_API_KEY="",
        AFRICASTALKING_API_KEY="sandbox-api-key",
        AFRICASTALKING_USERNAME="sandbox",
        AFRICASTALKING_SANDBOX=True,
    )
    @patch("apps.notifications.services._send_via_africastalking_sdk")
    def test_sms_send_africastalking_sandbox(self, mock_sdk):
        mock_sdk.return_value = {"SMSMessageData": {"Recipients": [{"status": "Success"}]}}
        log = SMSService.send("+260970000001", "Hello from sandbox")
        self.assertEqual(log.status, NotificationLog.Status.SENT)
        mock_sdk.assert_called_once_with("+260970000001", "Hello from sandbox")

    def test_notification_log_created(self):
        SMSService.send("+260970000002", "Hello")
        self.assertEqual(NotificationLog.objects.count(), 1)

    @override_settings(
        INFOBIP_API_KEY="test-sms-key",
        INFOBIP_BASE_URL="https://example.api.infobip.com",
        AFRICASTALKING_API_KEY="",
        SMS_GATEWAY_URL="",
    )
    @patch("apps.notifications.services._send_via_infobip_sms", return_value={"bulkId": "b1", "messages": [{"messageId": "m1"}]})
    def test_sms_send_via_infobip(self, mock_sms):
        log = SMSService.send("+260970000001", "Infobip SMS test")
        self.assertEqual(log.status, NotificationLog.Status.SENT)
        mock_sms.assert_called_once_with("+260970000001", "Infobip SMS test")
        self.assertEqual(log.provider_response.get("bulkId"), "b1")

    @override_settings(
        RESEND_API_KEY="",
        INFOBIP_API_KEY="test-api-key",
        INFOBIP_BASE_URL="https://example.api.infobip.com",
        INFOBIP_EMAIL_FROM="otp@example.com",
    )
    @patch.object(EmailService, "_send_via_infobip", return_value={"bulkId": "b1", "messages": [{"messageId": "m1"}]})
    def test_email_send_via_infobip(self, mock_infobip):
        log = EmailService.send("user@example.com", "Subject", "Body text")

        self.assertEqual(log.status, NotificationLog.Status.SENT)
        self.assertEqual(log.channel, NotificationLog.Channel.EMAIL)
        mock_infobip.assert_called_once_with("user@example.com", "Subject", "Body text")
        self.assertEqual(log.provider_response.get("bulkId"), "b1")

    def test_resend_from_normalizes_quoted_rfc_value(self):
        out = EmailService._normalize_resend_from('"Ulimi Connect <noreply@example.com>"')
        self.assertEqual(out, "Ulimi Connect <noreply@example.com>")

    def test_resend_from_bare_email(self):
        self.assertEqual(EmailService._normalize_resend_from("hello@example.org"), "hello@example.org")

    def test_resend_from_bare_domain_becomes_noreply(self):
        self.assertEqual(EmailService._normalize_resend_from("tehilla.app"), "noreply@tehilla.app")

    @override_settings(
        RESEND_API_KEY="re_test_key",
        RESEND_FROM_EMAIL="Ulimi Connect <noreply@example.com>",
    )
    @patch.object(EmailService, "_send_via_resend", return_value={"id": "email-id-1"})
    def test_email_send_prefers_resend_when_configured(self, mock_resend):
        log = EmailService.send("user@example.com", "Subject", "Body text")

        self.assertEqual(log.status, NotificationLog.Status.SENT)
        self.assertEqual(log.channel, NotificationLog.Channel.EMAIL)
        mock_resend.assert_called_once_with("user@example.com", "Subject", "Body text")
        self.assertEqual(log.provider_response.get("id"), "email-id-1")


class NotificationAPITestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.staff_user = User.objects.create_user(
            email="platform-staff@example.com",
            phone_number="+260970000010",
            password="Str0ng!Pass123",
            full_name="Platform Staff",
            role="moderator",
        )
        self.farmer_user = User.objects.create_user(
            email="farmer-notify@example.com",
            phone_number="+260970000011",
            password="Str0ng!Pass123",
            full_name="Farmer User",
            role="farmer",
        )

    @override_settings(SMS_GATEWAY_URL="", SMS_GATEWAY_API_KEY="")
    def test_staff_can_send_sms_notification(self):
        self.client.force_authenticate(self.staff_user)
        response = self.client.post(
            "/api/v1/notifications/send/sms/",
            {"phone_number": "+260970000100", "message": "A buyer is interested in your maize listing"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["channel"], NotificationLog.Channel.SMS)

    @override_settings(FIREBASE_CREDENTIALS_PATH="")
    def test_staff_can_send_push_notification(self):
        self.client.force_authenticate(self.staff_user)
        response = self.client.post(
            "/api/v1/notifications/send/push/",
            {"device_token": "device-token-1", "title": "Ulimi Connect", "body": "Payout available"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["channel"], NotificationLog.Channel.PUSH)

    @override_settings(FIREBASE_CREDENTIALS_PATH="/tmp/firebase.json")
    @patch("apps.notifications.services.PushService._send_via_firebase", return_value="firebase-message-id")
    def test_staff_can_send_push_notification_via_firebase(self, mock_send):
        self.client.force_authenticate(self.staff_user)
        response = self.client.post(
            "/api/v1/notifications/send/push/",
            {"device_token": "device-token-2", "title": "Ulimi Connect", "body": "Settlement complete"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], NotificationLog.Status.SENT)
        mock_send.assert_called_once()

    def test_staff_can_send_email_notification(self):
        self.client.force_authenticate(self.staff_user)
        response = self.client.post(
            "/api/v1/notifications/send/email/",
            {"to_email": "farmer@example.com", "subject": "Ulimi Connect update", "body": "Your listing was marked as sold."},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["channel"], NotificationLog.Channel.EMAIL)

    def test_farmer_cannot_send_notifications(self):
        self.client.force_authenticate(self.farmer_user)
        response = self.client.post(
            "/api/v1/notifications/send/sms/",
            {"phone_number": "+260970000101", "message": "Blocked"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_can_list_notification_logs_with_filters(self):
        NotificationLog.objects.create(
            recipient_phone="+260970000111",
            channel=NotificationLog.Channel.SMS,
            body="First",
            status=NotificationLog.Status.SENT,
        )
        NotificationLog.objects.create(
            recipient_email="second@example.com",
            channel=NotificationLog.Channel.EMAIL,
            subject="Second",
            body="Second",
            status=NotificationLog.Status.FAILED,
        )
        self.client.force_authenticate(self.staff_user)

        response = self.client.get("/api/v1/notifications/logs/?channel=EMAIL&status=FAILED")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["channel"], NotificationLog.Channel.EMAIL)

    def test_unauthenticated_cannot_list_notification_logs(self):
        response = self.client.get("/api/v1/notifications/logs/")
        self.assertEqual(response.status_code, 401)
