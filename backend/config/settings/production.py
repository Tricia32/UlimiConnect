"""
Ulimi Connect — production settings.

Extends base.py with DEBUG=False and hardened security.
"""

from .base import *  # noqa: F401, F403
import os

DEBUG = False

# ── Render & Host / CSRF wiring ─────────────────────────────────────
_render_hostname = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_hostname and _render_hostname not in ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS.append(_render_hostname)  # noqa: F405

CSRF_TRUSTED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())  # noqa: F405
    if origin.strip()
]
if _render_hostname:
    _render_origin = f"https://{_render_hostname}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)
for _cors_origin in CORS_ALLOWED_ORIGINS:  # noqa: F405
    if _cors_origin.startswith("https://") and _cors_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_cors_origin)

# ── Security ────────────────────────────────────────────────────────
# Gunicorn sees HTTP from Render/Traefik/Dokploy; without this, is_secure() is false and
# SecurityMiddleware 301-redirects every request to HTTPS (including CORS OPTIONS).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)  # noqa: F405
# Allow internal HTTP health probes (e.g. Render /healthz/) without a 301 redirect.
SECURE_REDIRECT_EXEMPT = [r"^healthz/?$"]
SECURE_HSTS_SECONDS = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# ── CORS — explicit origins only ───────────────────────────────────
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGIN_REGEXES = [
    pattern.strip()
    for pattern in config("CORS_ALLOWED_ORIGIN_REGEXES", default="", cast=Csv())  # noqa: F405
    if pattern.strip()
]

# ── Email — Resend (HTTP API + optional SMTP) or generic SMTP ───────
# Transactional email (EmailService) uses the Resend Python SDK when RESEND_API_KEY
# is set in base config; set RESEND_FROM_EMAIL or DEFAULT_FROM_EMAIL.
# See https://resend.com/docs and https://github.com/resend/resend-python
# Optional: Django send_mail() still uses SMTP — Resend SMTP or another provider.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
if RESEND_API_KEY:  # noqa: F405 — from base
    EMAIL_HOST = "smtp.resend.com"
    EMAIL_PORT = 587
    EMAIL_USE_TLS = True
    EMAIL_USE_SSL = False
    EMAIL_HOST_USER = "resend"
    EMAIL_HOST_PASSWORD = RESEND_API_KEY
else:
    EMAIL_HOST = config("EMAIL_HOST", default="smtp.gmail.com")
    EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
    EMAIL_USE_TLS = True
    EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
    EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
# Empty env would otherwise override base and break Resend `from` validation.
_dfe = config("DEFAULT_FROM_EMAIL", default="noreply@ulimiconnect.example").strip()
DEFAULT_FROM_EMAIL = _dfe or "noreply@ulimiconnect.example"  # noqa: F405 — may override base

# ── Static files — WhiteNoise ──────────────────────────────────────
_sec_idx = MIDDLEWARE.index("django.middleware.security.SecurityMiddleware")  # noqa: F405
MIDDLEWARE.insert(_sec_idx + 1, "whitenoise.middleware.WhiteNoiseMiddleware")  # noqa: F405
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

# ── Cache / Celery fallback when REDIS_URL is not configured ────────
_prod_redis_url = os.getenv("REDIS_URL", "").strip()
if not _prod_redis_url:
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
    CELERY_BROKER_URL = "memory://"
    CELERY_RESULT_BACKEND = "cache+memory://"
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "django_cache_table",
        }
    }

# ── Logging — structured for production ────────────────────────────
LOGGING["handlers"]["console"]["formatter"] = "verbose"  # noqa: F405
