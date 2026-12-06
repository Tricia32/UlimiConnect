"""
Ulimi Connect — production settings.

Extends base.py with DEBUG=False and hardened security.
"""

from .base import *  # noqa: F401, F403

DEBUG = False

# ── Security ────────────────────────────────────────────────────────
# Gunicorn sees HTTP from Traefik/Dokploy; without this, is_secure() is false and
# SecurityMiddleware 301-redirects every request to HTTPS (including CORS OPTIONS).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

SECURE_SSL_REDIRECT = True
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
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")  # noqa: F405
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# ── Logging — structured for production ────────────────────────────
LOGGING["handlers"]["console"]["formatter"] = "verbose"  # noqa: F405
