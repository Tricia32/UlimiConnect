"""Shared DRF / API field validation helpers."""

from __future__ import annotations

import re

from rest_framework import serializers

OTP_SIX_DIGITS = re.compile(r"^\d{6}$")


def validate_otp_code(value: str) -> str:
    if not value or not OTP_SIX_DIGITS.fullmatch(str(value).strip()):
        raise serializers.ValidationError("OTP must be exactly 6 digits.")
    return str(value).strip()
