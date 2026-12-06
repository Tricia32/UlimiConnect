"""Verify Google ID tokens and resolve / create local users."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from django.conf import settings
from django.db import transaction

try:
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token
except ImportError:  # pragma: no cover - exercised via startup/import path
    google_requests = None
    google_id_token = None

from .models import User

logger = logging.getLogger(__name__)


def verify_google_id_token(raw_token: str) -> dict[str, Any] | None:
    """Validate JWT and return Google's ID token claims, or None if invalid."""
    audiences = list(getattr(settings, "GOOGLE_OAUTH_CLIENT_IDS", ()) or ())
    if not audiences:
        return None
    if google_requests is None or google_id_token is None:
        raise RuntimeError("Google sign-in dependencies are not installed.")
    request = google_requests.Request()
    last_error: Exception | None = None
    for aud in audiences:
        try:
            return google_id_token.verify_oauth2_token(raw_token, request, audience=aud)
        except ValueError as exc:
            last_error = exc
            continue
    logger.debug("Google ID token verification failed: %s", last_error)
    return None


def _placeholder_phone(google_sub: str) -> str:
    digest = hashlib.sha256(google_sub.encode("utf-8")).hexdigest()
    return f"+g{digest[:13].lower()}"


def _display_name(claims: dict[str, Any], email: str) -> str:
    name = str(claims.get("name") or "").strip()
    if name:
        return name[:150]
    given = str(claims.get("given_name") or "").strip()
    family = str(claims.get("family_name") or "").strip()
    combined = f"{given} {family}".strip()
    if combined:
        return combined[:150]
    local = email.split("@", 1)[0] if email else ""
    return (local or "Ulimi Connect User")[:150]


@transaction.atomic
def get_or_create_user_from_google(claims: dict[str, Any]) -> User:
    """
    Find or create a user from verified Google ID token claims.

    Requires email_verified. New portal sign-ups default to farmer with unusable password.
    """
    sub = str(claims.get("sub") or "")
    if not sub:
        raise ValueError("Invalid Google token: missing subject.")

    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Google account has no email; use a Google account with an email address.")

    if not claims.get("email_verified"):
        raise ValueError("Google email is not verified.")

    user = User.objects.filter(google_sub=sub).first()
    if user:
        if not user.is_active:
            raise ValueError("This account is deactivated.")
        return user

    by_email = User.objects.filter(email__iexact=email).first()
    if by_email:
        if by_email.google_sub and by_email.google_sub != sub:
            raise ValueError("This email is already linked to a different Google account.")
        if not by_email.is_active:
            raise ValueError("This account is deactivated.")
        by_email.google_sub = sub
        by_email.save(update_fields=["google_sub"])
        return by_email

    phone = _placeholder_phone(sub)
    if User.objects.filter(phone_number=phone).exists():
        phone = f"+g{hashlib.sha256((sub + ':2').encode()).hexdigest()[:13].lower()}"

    display = _display_name(claims, email)
    user = User(
        email=email,
        full_name=display,
        phone_number=phone,
        role="farmer",
        google_sub=sub,
    )
    user.set_unusable_password()
    user.save()
    return user
