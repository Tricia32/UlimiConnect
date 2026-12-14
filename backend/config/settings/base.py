"""
Ulimi Connect — shared Django settings.

All environment-specific settings live in development.py / production.py.
Secrets are loaded via python-decouple (see .env.example).
"""

from celery.schedules import crontab
from datetime import timedelta
import os
from pathlib import Path

try:
    from decouple import Csv, config  # type: ignore
except Exception:

    class Csv:
        def __call__(self, value):
            if value is None:
                return []
            if isinstance(value, list):
                return value
            return [part.strip() for part in str(value).split(",") if part.strip()]

    def config(key, default=None, cast=None):
        value = os.getenv(key, default)
        if cast is None:
            return value
        if isinstance(cast, Csv):
            return cast(value)
        try:
            return cast(value)
        except Exception:
            return default


# ── Paths ───────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Auto-discover bundled GDAL/GEOS libraries from pyogrio/shapely wheels when
# system libgdal/libgeos are not installed on the developer workstation.
if os.name != "nt":
    import ctypes.util
    import sysconfig

    _site_packages = Path(sysconfig.get_paths().get("purelib", ""))
    if not config("GDAL_LIBRARY_PATH", default="") and not ctypes.util.find_library("gdal"):
        _bundled_gdal = sorted((_site_packages / "pyogrio.libs").glob("libgdal*.so*"))
        if _bundled_gdal:
            GDAL_LIBRARY_PATH = str(_bundled_gdal[0])
            _gdal_data = _site_packages / "pyogrio" / "gdal_data"
            _proj_data = _site_packages / "pyogrio" / "proj_data"
            if _gdal_data.is_dir():
                os.environ.setdefault("GDAL_DATA", str(_gdal_data))
            if _proj_data.is_dir():
                os.environ.setdefault("PROJ_LIB", str(_proj_data))
    elif config("GDAL_LIBRARY_PATH", default=""):
        GDAL_LIBRARY_PATH = config("GDAL_LIBRARY_PATH")

    if not config("GEOS_LIBRARY_PATH", default="") and not ctypes.util.find_library("geos_c"):
        _bundled_geos = sorted((_site_packages / "shapely.libs").glob("libgeos_c*.so*"))
        if _bundled_geos:
            GEOS_LIBRARY_PATH = str(_bundled_geos[0])
    elif config("GEOS_LIBRARY_PATH", default=""):
        GEOS_LIBRARY_PATH = config("GEOS_LIBRARY_PATH")

SECRET_KEY = config("DJANGO_SECRET_KEY", default="change-me-in-production")
QR_SECRET_KEY = config("QR_SECRET_KEY", default=SECRET_KEY)
QR_MAX_AGE_SECONDS = config("QR_MAX_AGE_SECONDS", default=86400, cast=int)

ALLOWED_HOSTS: list[str] = config("ALLOWED_HOSTS", default="", cast=Csv())

# ── Application definition ─────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "django_celery_beat",
    "django_celery_results",
    "drf_spectacular",
    "auditlog",
]

LOCAL_APPS = [
    "apps.authentication",
    "apps.farmers",
    "apps.payments",
    "apps.analytics",
    "apps.blockchain",
    "apps.cropguard",
    "apps.market_prices",
    "apps.agrobot",
    "apps.notifications",
    "apps.marketplace",
    "apps.deliveries",
    "apps.core",
    "apps.ussd",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ── Middleware ──────────────────────────────────────────────────────
MIDDLEWARE = [
    "utils.healthcheck.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "utils.request_id.RequestIDMiddleware",
    "utils.observability.RequestObservabilityMiddleware",
    "apps.payments.middleware.IdempotencyKeyMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Must run after Session + Authentication so request.user exists (see Django docs).
    "utils.admin_security.AdminSecurityMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "auditlog.middleware.AuditlogMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ── Database (PostGIS) ─────────────────────────────────────────────
from urllib.parse import parse_qs, unquote, urlparse


def _build_database_config() -> dict:
    import re

    # Strip any accidental terminal line-wrap newlines/spaces inside pasted URLs.
    database_url = re.sub(r"\s+", "", config("DATABASE_URL", default=""))
    conn_max_age = config("DB_CONN_MAX_AGE", default=60, cast=int)
    explicit_sslmode = config("DB_SSLMODE", default="").strip()

    if database_url:
        parsed = urlparse(database_url)
        host = parsed.hostname or "localhost"
        query = parse_qs(parsed.query)
        options: dict[str, str] = {}
        for key in (
            "sslmode",
            "channel_binding",
            "sslrootcert",
            "connect_timeout",
            "application_name",
            "options",
        ):
            if key in query and query[key]:
                options[key] = query[key][-1]

        if "sslmode" not in options:
            if explicit_sslmode:
                options["sslmode"] = explicit_sslmode
            elif host not in {"localhost", "127.0.0.1", "db"}:
                options["sslmode"] = "require"

        if "connect_timeout" not in options and host not in {"localhost", "127.0.0.1", "db"}:
            options["connect_timeout"] = "15"

        db_cfg: dict = {
            "ENGINE": "django.contrib.gis.db.backends.postgis",
            "NAME": unquote(parsed.path.lstrip("/")) or "ulimiconnect",
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": host,
            "PORT": str(parsed.port or 5432),
            "CONN_MAX_AGE": conn_max_age,
            "CONN_HEALTH_CHECKS": True,
        }
        if options:
            db_cfg["OPTIONS"] = options
        if "-pooler" in host:
            # Neon PgBouncer transaction pooler compatibility for GeoDjango/psycopg3
            db_cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
            if db_cfg["CONN_MAX_AGE"] > 0:
                db_cfg["CONN_MAX_AGE"] = 0
        return db_cfg

    db_cfg = {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": config("DB_NAME", default="ulimiconnect"),
        "USER": config("DB_USER", default="ulimiconnect"),
        "PASSWORD": config("DB_PASSWORD", default=""),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default="5432"),
        "CONN_MAX_AGE": conn_max_age,
        "CONN_HEALTH_CHECKS": True,
    }
    if explicit_sslmode:
        db_cfg["OPTIONS"] = {"sslmode": explicit_sslmode}
    return db_cfg


DATABASES = {"default": _build_database_config()}

# ── Custom User model ──────────────────────────────────────────────
AUTH_USER_MODEL = "authentication.CustomUser"

# ── Password hashing ────────────────────────────────────────────────
# Keep auth hashing on Django's built-in algorithms so local test
# environments do not require optional third-party crypto packages.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
]

# ── Password validation ────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {
        "NAME": "apps.authentication.password_validators.UlimiConnectPasswordValidator",
    },
]

# ── Internationalisation ───────────────────────────────────────────
LANGUAGE_CODE = "en-zm"
TIME_ZONE = "Africa/Lusaka"
USE_I18N = True
USE_TZ = True

from django.utils.translation import gettext_lazy as _

LANGUAGES = [
    ("en", _("English")),
    ("bem", _("Bemba")),
    ("nya", _("Nyanja")),
    ("ton", _("Tonga")),
]

LOCALE_PATHS = [
    BASE_DIR / "locale",
]

# ── Static / Media ─────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ── Cloudflare R2 Storage ───────────────────────────────────────────
R2_ENDPOINT_URL = config("R2_ENDPOINT_URL", default="")
R2_ACCESS_KEY_ID = config("R2_ACCESS_KEY_ID", default="")
R2_SECRET_ACCESS_KEY = config("R2_SECRET_ACCESS_KEY", default="")
R2_BUCKET_NAME = config("R2_BUCKET_NAME", default="")
R2_PUBLIC_URL = config("R2_PUBLIC_URL", default="")
MAPBOX_ACCESS_TOKEN = config("MAPBOX_ACCESS_TOKEN", default="")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── DRF ─────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.authentication.authentication.EnforcedJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "utils.pagination.UlimiConnectCursorPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/day",
        "user": "5000/hour",
        "login": "100/hour",
        "otp_request": "100/hour",
        "otp_verify": "100/hour",
        "password_reset": "30/hour",
        "payment_initiate": "30/hour",
        "agrobot_whatsapp": "120/hour",
        "agrobot_ussd": "240/hour",
    },
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.custom_exception_handler",
}

# ── Simple JWT ──────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=24),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=24),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "TOKEN_OBTAIN_SERIALIZER": "apps.authentication.serializers.CustomTokenObtainPairSerializer",
}

# ── Auth / OTP bypass (dev / emergency only) ────────────────────────
# When True (see development.py default): POST /auth/login/ returns JWT after password-only check;
# OTP verify accepts any code; signup treats phone as verified; password-reset OTP is not checked.
# Controlled by ALLOW_ANY_OTP_IN_DEBUG; keep False in production.
ALLOW_ANY_OTP_IN_DEBUG = config("ALLOW_ANY_OTP_IN_DEBUG", default=False, cast=bool)
# Default 6-digit OTP stored in auth_otp_token (set empty to disable default OTP).
DEFAULT_OTP_CODE = config("DEFAULT_OTP_CODE", default="123456").strip()

# ── Spectacular (OpenAPI docs) ──────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "Ulimi Connect API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_SETTINGS": {
        "persistAuthorization": True,
    },
    "ENUM_NAME_OVERRIDES": {
        "PaymentRecordStatus": "apps.payments.models.PaymentRecord.Status",
        "NotificationLogStatus": "apps.notifications.models.NotificationLog.Status",
        "ProduceListingStatus": "apps.marketplace.models.ProduceListing.Status",
        "ListingInquiryStatus": "apps.marketplace.models.ListingInquiry.Status",
        "ListingReportStatus": "apps.marketplace.models.ListingReport.Status",
    },
}

# ── CORS ────────────────────────────────────────────────────────────
# Origins must be like https://app.example.com (no path; django-cors-headers rejects trailing /).
CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:5173",
    cast=Csv(),
)
CORS_ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in CORS_ALLOWED_ORIGINS if origin.strip()]

# ── Celery ──────────────────────────────────────────────────────────
REDIS_URL = config("REDIS_URL", default="redis://localhost:6379/0")

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_TASK_TRACK_STARTED = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BEAT_SCHEDULE = {
    "farmerscore-recompute-nightly": {
        "task": "analytics.nightly_recompute_all_scores",
        "schedule": crontab(minute=0, hour=0),  # 00:00 UTC = 02:00 CAT
    },
    "pricepulse-zamace": {
        "task": "market_prices.refresh_zamace",
        "schedule": crontab(minute=15, hour="6,12,18"),
    },
    "pricepulse-refresh-daily": {
        "task": "market_prices.refresh_market_prices",
        "schedule": crontab(minute=0, hour=4),  # 04:00 UTC = 06:00 CAT
    },
    "marketplace-expire-stale-listings": {
        "task": "marketplace.expire_stale_listings",
        "schedule": crontab(minute=30),  # hourly
    },
    "blockchain-anchor-polygon": {
        "task": "blockchain.anchor_ledger_to_polygon",
        "schedule": crontab(minute="*/10"),  # every 10 minutes UTC
    },
}

# ── Caches — Redis ─────────────────────────────────────────────────
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "ulimiconnect",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    }
}

# ── Logging ─────────────────────────────────────────────────────────
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "pii_masking": {
            "()": "utils.logging.PIIMaskingFilter",
        },
        "scanner_noise": {
            "()": "utils.logging.ScannerNoiseFilter",
        },
    },
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {process:d} {thread:d} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
            "filters": ["pii_masking"],
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "ulimiconnect.log"),
            "maxBytes": 10 * 1024 * 1024,  # 10 MB
            "backupCount": 5,
            "formatter": "verbose",
            "filters": ["pii_masking"],
        },
        "error_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "error.log"),
            "maxBytes": 10 * 1024 * 1024,  # 10 MB
            "backupCount": 5,
            "formatter": "verbose",
            "filters": ["pii_masking", "scanner_noise"],
            "level": "WARNING",
        },
    },
    "root": {
        "handlers": ["console", "file", "error_file"],
        "level": "INFO",
    },
    "loggers": {
        "django": {
            "handlers": ["console", "file", "error_file"],
            "level": "INFO",
            "propagate": False,
        },
        "apps": {
            "handlers": ["console", "file", "error_file"],
            "level": "DEBUG",
            "propagate": False,
        },
        "observability": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# ── SMS / Push / Email gateways ────────────────────────────────────
SMS_GATEWAY_URL = config("SMS_GATEWAY_URL", default="")
SMS_GATEWAY_API_KEY = config("SMS_GATEWAY_API_KEY", default="")
# Africa's Talking (official SDK). If AFRICASTALKING_API_KEY is set, it takes priority over the generic JSON gateway.
# Sandbox: AFRICASTALKING_SANDBOX=1 and username is always "sandbox" per AT. Live: SANDBOX=0 and AFRICASTALKING_USERNAME=your production app name.
AFRICASTALKING_API_KEY = config("AFRICASTALKING_API_KEY", default="")
AFRICASTALKING_USERNAME = config("AFRICASTALKING_USERNAME", default="sandbox")
AFRICASTALKING_SANDBOX = config("AFRICASTALKING_SANDBOX", default="1", cast=bool)

FIREBASE_CREDENTIALS_PATH = config("FIREBASE_CREDENTIALS_PATH", default="")

# Infobip SMS + Email API (Authorization: App <API key> per Infobip docs).
# When INFOBIP_API_KEY and INFOBIP_BASE_URL are set, SMS is sent via Infobip
# (takes priority over Africa's Talking and the generic HTTP gateway).
# Also used for transactional email (staff OTP, welcome mail, notification API)
# when Resend is not configured.
# Base URL: Infobip portal → API URL (e.g. https://xxxx.api.infobip.com).
INFOBIP_API_KEY = config("INFOBIP_API_KEY", default="")
INFOBIP_BASE_URL = config("INFOBIP_BASE_URL", default="").strip()
INFOBIP_EMAIL_FROM = config("INFOBIP_EMAIL_FROM", default="").strip()
# Registered SMS sender (alphanumeric or phone number) approved in Infobip.
# Required for SMS delivery; without it messages hang in PENDING_ENROUTE.
# Register at Infobip portal → Channels → SMS → Senders.
INFOBIP_SMS_SENDER = config("INFOBIP_SMS_SENDER", default="").strip()

# Resend REST API (https://resend.com/docs). Used by apps.notifications EmailService.
# Create an API key: https://resend.com/docs/dashboard/api-keys/introduction
# Python SDK: https://github.com/resend/resend-python
# When RESEND_API_KEY is set, EmailService uses the API first (before Infobip / Django send_mail).
RESEND_API_KEY = config("RESEND_API_KEY", default="").strip()
# Full email or "Name <email@domain>"; not the domain alone (e.g. use noreply@tehilla.app, not tehilla.app).
# Verified in Resend, or onboarding@resend.dev for tests. Bare domains are coerced to noreply@<domain> with a log warning.
RESEND_FROM_EMAIL = config("RESEND_FROM_EMAIL", default="").strip()
# Resend requires `from` like `a@b.com` or `Name <a@b.com>`; Django’s implicit default `webmaster@localhost` is rejected.
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="onboarding@resend.dev").strip() or "onboarding@resend.dev"

# ── ZIAMIS Integration ─────────────────────────────────────────────
ZIAMIS_BASE_URL = config("ZIAMIS_BASE_URL", default="")
ZIAMIS_API_KEY = config("ZIAMIS_API_KEY", default="")

# ── Payment adapters ───────────────────────────────────────────────
# Lipila collections: mobile money and card.
# Primary env keys: LIPILA_BASE_URL, LIPILA_API_KEY, LIPILA_WEBHOOK_SECRET
# Legacy fallbacks: LENCO_BASE_URL, LENCO_API_URL, LENCO_API_KEY, LENCO_SECRET_KEY
LIPILA_MODE = config("LIPILA_MODE", default="collections")
_LipilaBase = config("LIPILA_BASE_URL", default="")
_LipilaLegacyBase = config("LENCO_BASE_URL", default="")
_LipilaApiUrlLegacy = config("LENCO_API_URL", default="")
_LipilaDefaultApi = "https://api.lipila.dev"
LIPILA_BASE_URL = (_LipilaBase or _LipilaLegacyBase or _LipilaApiUrlLegacy or _LipilaDefaultApi).rstrip("/")
_LipilaKey = config("LIPILA_API_KEY", default="")
_LipilaLegacyKey = config("LENCO_API_KEY", default="")
_LipilaSecretLegacy = config("LENCO_SECRET_KEY", default="")
LIPILA_API_KEY = _LipilaKey or _LipilaLegacyKey or _LipilaSecretLegacy
LIPILA_REDIRECT_URL = config("LIPILA_REDIRECT_URL", default="")
# Used when LIPILA_REDIRECT_URL / LENCO_REDIRECT_URL are empty (card backUrl + redirectUrl).
FRONTEND_URL = config("FRONTEND_URL", default="").strip()
LIPILA_DEFAULT_ADDRESS = config("LIPILA_DEFAULT_ADDRESS", default="Ulimi Connect payer")
LIPILA_DEFAULT_ZIP = config("LIPILA_DEFAULT_ZIP", default="10101")
LIPILA_CALLBACK_URL = config("LIPILA_CALLBACK_URL", default="")
LIPILA_WEBHOOK_SECRET = config("LIPILA_WEBHOOK_SECRET", default="") or config("LENCO_WEBHOOK_SECRET", default="")
LIPILA_MOMO_COLLECTION_PATH = config(
    "LIPILA_MOMO_COLLECTION_PATH", default="/api/v1/collections/mobile-money"
)
LIPILA_CARD_COLLECTION_PATH = config(
    "LIPILA_CARD_COLLECTION_PATH", default="/api/v1/collections/card"
)
LIPILA_COLLECTION_STATUS_PATH = config(
    "LIPILA_COLLECTION_STATUS_PATH", default="/api/v1/collections/check-status"
)
# Collections (pay-in) status: GET {LIPILA_BASE_URL}/api/v1/collections/check-status?referenceId={reference}
LIPILA_COLLECTIONS_STATUS_PATH = config(
    "LIPILA_COLLECTIONS_STATUS_PATH",
    default="/api/v1/collections/check-status",
)
LIPILA_STATUS_PATH_TEMPLATE = config(
    "LIPILA_STATUS_PATH_TEMPLATE", default="/api/v1/collections/check-status"
)
LIPILA_REVERSAL_PATH_TEMPLATE = config(
    "LIPILA_REVERSAL_PATH_TEMPLATE",
    default="/api/v1/collections/reverse",
)
# ── Lipila disbursements (B2C payouts) ─────────────────────────────
LIPILA_MOMO_DISBURSEMENT_PATH = config(
    "LIPILA_MOMO_DISBURSEMENT_PATH",
    default="/api/v1/disbursements/mobile-money",
)
LIPILA_BANK_DISBURSEMENT_PATH = config(
    "LIPILA_BANK_DISBURSEMENT_PATH",
    default="/api/v1/disbursements/bank",
)
LIPILA_DISBURSEMENT_STATUS_PATH = config(
    "LIPILA_DISBURSEMENT_STATUS_PATH",
    default="/api/v1/disbursements/check-status",
)
# Backward compatibility aliases for the old naming.
LENCO_COLLECTIONS_STATUS_PATH = LIPILA_COLLECTIONS_STATUS_PATH
LENCO_STATUS_PATH_TEMPLATE = LIPILA_STATUS_PATH_TEMPLATE
LENCO_REVERSAL_PATH_TEMPLATE = LIPILA_REVERSAL_PATH_TEMPLATE
LENCO_WIDGET_SCRIPT_URL = config("LENCO_WIDGET_SCRIPT_URL", default="")
LENCO_API_URL = LIPILA_BASE_URL
LENCO_SECRET_KEY = LIPILA_API_KEY

BANK_TRANSFER_API_URL = config("BANK_TRANSFER_API_URL", default="")
BANK_TRANSFER_API_KEY = config("BANK_TRANSFER_API_KEY", default="")
BANK_TRANSFER_PAYMENTS_PATH = config("BANK_TRANSFER_PAYMENTS_PATH", default="/payments")
BANK_TRANSFER_STATUS_PATH_TEMPLATE = config(
    "BANK_TRANSFER_STATUS_PATH_TEMPLATE", default="/payments/{reference}"
)
BANK_TRANSFER_REVERSAL_PATH_TEMPLATE = config(
    "BANK_TRANSFER_REVERSAL_PATH_TEMPLATE", default="/payments/{reference}/reverse"
)

PAYMENT_WEBHOOK_SECRET = config("PAYMENT_WEBHOOK_SECRET", default="")

# ── Blockchain ─────────────────────────────────────────────────────
BLOCKCHAIN_ANCHOR_INTERVAL = config("BLOCKCHAIN_ANCHOR_INTERVAL", default=10, cast=int)
BLOCKCHAIN_RPC_URL = config("BLOCKCHAIN_RPC_URL", default="https://polygon-rpc.com")
BLOCKCHAIN_CHAIN_ID = config("BLOCKCHAIN_CHAIN_ID", default=137, cast=int)
BLOCKCHAIN_GAS_LIMIT = config("BLOCKCHAIN_GAS_LIMIT", default=21064, cast=int)
BLOCKCHAIN_ACCOUNT_ADDRESS = config("BLOCKCHAIN_ACCOUNT_ADDRESS", default="")
BLOCKCHAIN_PRIVATE_KEY = config("BLOCKCHAIN_PRIVATE_KEY", default="")

# ── CropGuard / ML ─────────────────────────────────────────────────
CROPGUARD_MODEL_PATH = config(
    "CROPGUARD_MODEL_PATH",
    default=str(BASE_DIR / "apps/analytics/ml_models"),
)

# ── WhatsApp / USSD ────────────────────────────────────────────────
WHATSAPP_VERIFY_TOKEN = config("WHATSAPP_VERIFY_TOKEN", default="")
WHATSAPP_API_TOKEN = config("WHATSAPP_API_TOKEN", default="")
WHATSAPP_WEBHOOK_SECRET = config("WHATSAPP_WEBHOOK_SECRET", default="")
WHATSAPP_PHONE_NUMBER_ID = config("WHATSAPP_PHONE_NUMBER_ID", default="")
WHATSAPP_API_BASE_URL = config(
    "WHATSAPP_API_BASE_URL", default="https://graph.facebook.com/v21.0"
)
USSD_CALLBACK_SECRET = config("USSD_CALLBACK_SECRET", default="")

# ── Google Sign-In (OAuth 2.0 / OpenID Connect ID tokens) ─────────────
# Comma-separated Web client IDs from Google Cloud Console (OAuth 2.0 Client ID).
# Frontend must use the same client ID (VITE_GOOGLE_CLIENT_ID).
GOOGLE_OAUTH_CLIENT_IDS: tuple[str, ...] = tuple(
    x.strip()
    for x in config("GOOGLE_OAUTH_CLIENT_IDS", default="", cast=Csv())
    if x.strip()
)

# ── Facial biometrics ────────────────────────────────────────────────
# Cosine similarity threshold for face match (0.85 = 85% similarity required).
BIOMETRIC_MATCH_THRESHOLD = config(
    "BIOMETRIC_MATCH_THRESHOLD", default=0.85, cast=float
)
