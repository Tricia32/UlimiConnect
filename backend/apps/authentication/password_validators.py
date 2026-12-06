"""Ulimi Connect password policy (aligns with portal: min length + letter + digit)."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class UlimiConnectPasswordValidator:
    """Require at least one letter and one digit (in addition to Django min-length)."""

    def validate(self, password: str, user=None) -> None:
        if not re.search(r"[A-Za-z]", password):
            raise ValidationError(
                _("This password must contain at least one letter."),
                code="password_no_letter",
            )
        if not re.search(r"\d", password):
            raise ValidationError(
                _("This password must contain at least one digit."),
                code="password_no_digit",
            )

    def get_help_text(self) -> str:
        return _("Your password must include at least one letter and one digit.")
