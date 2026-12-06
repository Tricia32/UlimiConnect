"""Notification dispatch services — SMS, Push, and Email."""
import json
import logging
import re
from email.utils import formataddr, parseaddr
from importlib import import_module

import requests
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from .models import NotificationLog

logger = logging.getLogger(__name__)

_africastalking_initialized = False


def _africastalking_at_username() -> str:
    """Sandbox app username is always *sandbox* (Africa's Talking). Live uses *AFRICASTALKING_USERNAME* from the dashboard."""
    if settings.AFRICASTALKING_SANDBOX:
        return "sandbox"
    return (settings.AFRICASTALKING_USERNAME or "").strip()


def _send_via_africastalking_sdk(phone_number: str, message: str):
    try:
        import africastalking
    except ModuleNotFoundError as exc:
        raise RuntimeError("africastalking is not installed") from exc

    global _africastalking_initialized
    username = _africastalking_at_username()
    if not settings.AFRICASTALKING_SANDBOX and not username:
        raise ValueError(
            "Set AFRICASTALKING_USERNAME to your production app username when AFRICASTALKING_SANDBOX=0."
        )
    if not _africastalking_initialized:
        africastalking.initialize(username, settings.AFRICASTALKING_API_KEY)
        _africastalking_initialized = True
    response = africastalking.SMS.send(message, [phone_number])
    if isinstance(response, dict):
        return response
    if isinstance(response, str):
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            return {"response": response}
    return {"response": str(response)}


def _send_via_infobip_sms(phone_number: str, message: str) -> dict:
    from infobip_api_client.api.sms_api import SmsApi
    from infobip_api_client.api_client import ApiClient, Configuration
    from infobip_api_client.models.sms_destination import SmsDestination
    from infobip_api_client.models.sms_message import SmsMessage
    from infobip_api_client.models.sms_message_content import SmsMessageContent
    from infobip_api_client.models.sms_request import SmsRequest
    from infobip_api_client.models.sms_text_content import SmsTextContent

    client_config = Configuration(
        host=settings.INFOBIP_BASE_URL.strip(),
        api_key=settings.INFOBIP_API_KEY.strip(),
    )
    api_client = ApiClient(client_config)
    sms_api = SmsApi(api_client)

    sender = (getattr(settings, "INFOBIP_SMS_SENDER", "") or "").strip()
    if not sender:
        logger.warning(
            "INFOBIP_SMS_SENDER is not set — messages may hang in PENDING_ENROUTE. "
            "Register a sender at Infobip → Channels → SMS → Senders."
        )

    text_content = SmsTextContent(text=message)
    msg_content = SmsMessageContent()
    msg_content.actual_instance = text_content

    sms_request = SmsRequest(
        messages=[
            SmsMessage(
                sender=sender or None,
                content=msg_content,
                destinations=[SmsDestination(to=phone_number)],
            )
        ]
    )
    response = sms_api.send_sms_messages(sms_request=sms_request)
    if hasattr(response, "model_dump"):
        return response.model_dump(mode="json")
    return {"raw": str(response)}


_PLACEHOLDER_PATTERN = re.compile(r"^(REPLACE_ME|your_|<.*>|change_me)$", re.IGNORECASE)


def _is_configured(value: str) -> bool:
    """Return ``False`` for empty strings or known placeholder values."""
    return bool(value) and not bool(_PLACEHOLDER_PATTERN.match(value.strip()))


class SMSService:
    """Send SMS via Africa's Talking SDK → generic HTTP gateway → Infobip, or log-only."""

    @staticmethod
    def send(phone_number: str, message: str) -> NotificationLog:
        log = NotificationLog.objects.create(
            recipient_phone=phone_number,
            channel=NotificationLog.Channel.SMS,
            body=message,
        )
        try:
            if _is_configured(getattr(settings, "AFRICASTALKING_API_KEY", "")):
                payload = _send_via_africastalking_sdk(phone_number, message)
                log.status = NotificationLog.Status.SENT
                log.provider_response = payload
                log.sent_at = timezone.now()
            elif _is_configured(settings.SMS_GATEWAY_URL):
                resp = requests.post(
                    settings.SMS_GATEWAY_URL,
                    json={"to": phone_number, "message": message},
                    headers={"Authorization": f"Bearer {settings.SMS_GATEWAY_API_KEY}"},
                    timeout=15,
                )
                resp.raise_for_status()
                log.status = NotificationLog.Status.SENT
                log.provider_response = resp.json()
                log.sent_at = timezone.now()
            elif _is_configured(settings.INFOBIP_API_KEY) and _is_configured(settings.INFOBIP_BASE_URL):
                payload = _send_via_infobip_sms(phone_number, message)
                log.status = NotificationLog.Status.SENT
                log.provider_response = payload
                log.sent_at = timezone.now()
            else:
                logger.warning("SMS gateway not configured — message logged only.")
                log.status = NotificationLog.Status.SKIPPED
                log.provider_response = {"reason": "SMS_GATEWAY_NOT_CONFIGURED"}
                log.sent_at = timezone.now()
        except Exception as exc:
            log.status = NotificationLog.Status.FAILED
            log.provider_response = {"error": str(exc)}
            logger.error("SMS send failed to %s: %s", phone_number, exc)
        log.save(update_fields=["status", "provider_response", "sent_at"])
        return log


class NotificationService:
    """Project-wide name for notification dispatch; USSD and jobs call this entry point."""

    @staticmethod
    def send_sms(phone_number: str, message: str) -> NotificationLog:
        return SMSService.send(phone_number, message)


class PushService:
    """Send push notifications via Firebase Cloud Messaging."""

    @staticmethod
    def _firebase_modules():
        try:
            firebase_admin = import_module("firebase_admin")
            credentials = import_module("firebase_admin.credentials")
            messaging = import_module("firebase_admin.messaging")
            return firebase_admin, credentials, messaging
        except Exception:
            return None

    @classmethod
    def _firebase_app(cls):
        modules = cls._firebase_modules()
        if modules is None:
            raise RuntimeError("firebase_admin is not installed")

        firebase_admin, credentials, _ = modules
        existing_apps = getattr(firebase_admin, "_apps", None)
        if existing_apps:
            return firebase_admin.get_app()

        certificate = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        return firebase_admin.initialize_app(certificate)

    @classmethod
    def _send_via_firebase(cls, *, device_token: str, title: str, body: str) -> str:
        modules = cls._firebase_modules()
        if modules is None:
            raise RuntimeError("firebase_admin is not installed")

        _, _, messaging = modules
        app = cls._firebase_app()
        message = messaging.Message(
            token=device_token,
            notification=messaging.Notification(title=title, body=body),
        )
        return str(messaging.send(message, app=app))

    @staticmethod
    def send(device_token: str, title: str, body: str) -> NotificationLog:
        log = NotificationLog.objects.create(
            recipient_phone=device_token,
            channel=NotificationLog.Channel.PUSH,
            subject=title,
            body=body,
        )
        try:
            if not settings.FIREBASE_CREDENTIALS_PATH:
                logger.warning("Firebase not configured — push logged only.")
                log.status = NotificationLog.Status.SKIPPED
                log.provider_response = {"reason": "FIREBASE_NOT_CONFIGURED"}
                log.sent_at = timezone.now()
                log.save(update_fields=["status", "provider_response", "sent_at"])
                return log

            message_id = PushService._send_via_firebase(device_token=device_token, title=title, body=body)
            log.status = NotificationLog.Status.SENT
            log.provider_response = {"message_id": message_id}
            log.sent_at = timezone.now()
            logger.info("Push notification sent to %s: %s", device_token[:20], title)
        except Exception as exc:
            log.status = NotificationLog.Status.FAILED
            log.provider_response = {"error": str(exc)}
            logger.error("Push send failed: %s", exc)
        log.save(update_fields=["status", "provider_response", "sent_at"])
        return log


class EmailService:
    """Send email via Resend API when configured, else Infobip, else Django's email backend."""

    @staticmethod
    def _resend_enabled() -> bool:
        return bool((getattr(settings, "RESEND_API_KEY", "") or "").strip())

    @staticmethod
    def _normalize_resend_from(raw: str) -> str:
        """Resend only accepts `email@domain` or `Name <email@domain>`; fix quotes and display names."""
        s = (raw or "").strip()
        if not s:
            return ""
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            s = s[1:-1].strip()
        name, addr = parseaddr(s)
        addr = (addr or "").strip()
        if addr and "@" in addr:
            name = (name or "").strip()
            if name:
                return formataddr((name, addr))
            return addr
        m = re.search(r"[\w.+\-]+@[\w.\-]+\.[A-Za-z]{2,}", s)
        if m:
            return m.group(0)
        # Bare domain (e.g. tehilla.app) — Resend requires user@domain; common .env mistake.
        if "@" not in s and re.match(
            r"^[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?)+$",
            s,
        ):
            out = f"noreply@{s}"
            logger.warning(
                "Email sender was configured as a domain only (%r); using %r. "
                "Set RESEND_FROM_EMAIL to a full address e.g. noreply@%s or 'Ulimi Connect <noreply@%s>'.",
                s,
                out,
                s,
                s,
            )
            return out
        return ""

    @staticmethod
    def _resend_from_address() -> str:
        explicit = (getattr(settings, "RESEND_FROM_EMAIL", "") or "").strip()
        if explicit:
            return EmailService._normalize_resend_from(explicit)
        fallback = (getattr(settings, "DEFAULT_FROM_EMAIL", "") or "").strip()
        return EmailService._normalize_resend_from(fallback)

    @staticmethod
    def _send_via_resend(to_email: str, subject: str, body: str) -> dict:
        """Send using the official Resend Python SDK (https://github.com/resend/resend-python)."""
        import resend

        resend.api_key = settings.RESEND_API_KEY.strip()
        from_addr = EmailService._resend_from_address()
        if not from_addr:
            raise ValueError(
                "Resend is enabled but the sender could not be parsed. "
                "Set RESEND_FROM_EMAIL or DEFAULT_FROM_EMAIL to a valid "
                "`email@example.com` or `Name <email@example.com>` (domain verified in Resend), "
                "or use `onboarding@resend.dev` for testing."
            )
        params = {
            "from": from_addr,
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
        result = resend.Emails.send(params)
        if isinstance(result, dict):
            return result
        if hasattr(result, "model_dump"):
            return result.model_dump(mode="json")
        rid = getattr(result, "id", None)
        return {"id": rid} if rid is not None else {"raw": str(result)}

    @staticmethod
    def _infobip_enabled() -> bool:
        key = (getattr(settings, "INFOBIP_API_KEY", "") or "").strip()
        base = (getattr(settings, "INFOBIP_BASE_URL", "") or "").strip()
        return bool(key and base)

    @staticmethod
    def _infobip_sender() -> str:
        explicit = (getattr(settings, "INFOBIP_EMAIL_FROM", "") or "").strip()
        if explicit:
            return explicit
        return (getattr(settings, "DEFAULT_FROM_EMAIL", "") or "").strip()

    @staticmethod
    def _send_via_infobip(to_email: str, subject: str, body: str) -> dict:
        """Send using [infobip-api-python-client](https://github.com/infobip/infobip-api-python-client)."""
        from infobip_api_client.api.email_api import EmailApi
        from infobip_api_client.api_client import ApiClient, Configuration
        from infobip_api_client.models.email_group_destination import EmailGroupDestination
        from infobip_api_client.models.email_message import EmailMessage
        from infobip_api_client.models.email_message_content import EmailMessageContent
        from infobip_api_client.models.email_request import EmailRequest
        from infobip_api_client.models.email_to_destination import EmailToDestination

        sender = EmailService._infobip_sender()
        if not sender:
            raise ValueError(
                "Infobip email is enabled but no sender is set. "
                "Configure INFOBIP_EMAIL_FROM or DEFAULT_FROM_EMAIL (verified in Infobip)."
            )

        client_config = Configuration(
            host=settings.INFOBIP_BASE_URL.strip(),
            api_key=settings.INFOBIP_API_KEY.strip(),
        )
        api_client = ApiClient(client_config)
        email_api = EmailApi(api_client)
        request = EmailRequest(
            messages=[
                EmailMessage(
                    sender=sender,
                    destinations=[
                        EmailGroupDestination(
                            to=[EmailToDestination(destination=to_email)],
                        )
                    ],
                    content=EmailMessageContent(subject=subject, text=body),
                )
            ]
        )
        response = email_api.send_email(request)
        if hasattr(response, "model_dump"):
            return response.model_dump(mode="json")
        return {"raw": str(response)}

    @staticmethod
    def send(to_email: str, subject: str, body: str) -> NotificationLog:
        log = NotificationLog.objects.create(
            recipient_email=to_email,
            channel=NotificationLog.Channel.EMAIL,
            subject=subject,
            body=body,
        )
        try:
            if EmailService._resend_enabled():
                payload = EmailService._send_via_resend(to_email, subject, body)
                log.status = NotificationLog.Status.SENT
                log.provider_response = payload
                log.sent_at = timezone.now()
                logger.info("Resend email sent to %s: %s", to_email, subject)
            elif EmailService._infobip_enabled():
                payload = EmailService._send_via_infobip(to_email, subject, body)
                log.status = NotificationLog.Status.SENT
                log.provider_response = payload
                log.sent_at = timezone.now()
                logger.info("Infobip email sent to %s: %s", to_email, subject)
            else:
                send_mail(
                    subject=subject,
                    message=body,
                    from_email=None,  # Uses DEFAULT_FROM_EMAIL
                    recipient_list=[to_email],
                    fail_silently=False,
                )
                log.status = NotificationLog.Status.SENT
                log.sent_at = timezone.now()
                logger.info("Email sent to %s: %s", to_email, subject)
        except Exception as exc:
            log.status = NotificationLog.Status.FAILED
            log.provider_response = {"error": str(exc)}
            logger.error("Email send failed to %s: %s", to_email, exc)
        log.save(update_fields=["status", "provider_response", "sent_at"])
        return log
