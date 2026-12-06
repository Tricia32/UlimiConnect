"""PII masking utilities for Django logging."""

from __future__ import annotations

import logging
import re
from typing import Any

# Regex patterns matching common vulnerability scanner / recon probes.
# Any 404 log message whose path matches one of these will be demoted
# from WARNING to DEBUG so it does not flood error logs.
_SCAN_NOISE_PATTERNS = re.compile(
    r"(?:/(?:\.env|\.git|\.aws|\.svn|\.hg|\.dockerenv|\.docker|\.vscode"
    r"|wp-admin|wp-login|wp-content|wp-json|wp-includes"
    r"|phpinfo|phpmyadmin|phpMyAdmin|_phpinfo|adminer|pma/"
    r"|info\.php|test\.php|xmlrpc\.php|wp-cron\.php"
    r"|config\.json|composer\.json|package\.json|yarn\.lock"
    r"|\.well-known|actuator|api/v1/\.env|api/\.env"
    r"|vendor/phpunit|console|manager/html"
    r"|elmah|webui|solr/|jenkins|server-status"
    r"|cgi-bin|\.aspx|\.jsp|\.war|\.sql|\.bak|\.zip|\.tar|\.gz"
    r")[/?]?\S*)"
)


class ScannerNoiseFilter(logging.Filter):
    """Demote 404 WARNINGs from known vulnerability-scan patterns to DEBUG.

    Attach this filter to handlers that should stay quiet when bots
    probe non-existent sensitive paths.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            path = getattr(record, "request", None)
            msg = str(record.msg) if record.msg else ""
            if _SCAN_NOISE_PATTERNS.search(msg):
                record.levelno = logging.DEBUG
                record.levelname = "DEBUG"
        return True


class PIIMaskingFilter(logging.Filter):
    """Redact sensitive values from log records before handlers emit them."""

    NRC_PATTERN = re.compile(r"\d{6}/\d{2}/\d{1}")
    PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?260[79][0-9]{8}|0[79][0-9]{8})(?!\d)")
    AMOUNT_PATTERN = re.compile(r'(["\']?(?:amount_zmw|amount)["\']?\s*[:=]\s*)\d(?:[\d,]*\d)?(?:\.\d+)?')
    ACCOUNT_PATTERN = re.compile(r"\b\d{8,16}(?!/)\b")

    @classmethod
    def _mask_text(cls, value: str) -> str:
        masked = cls.NRC_PATTERN.sub("[NRC-REDACTED]", value)
        masked = cls.PHONE_PATTERN.sub("[PHONE-REDACTED]", masked)
        masked = cls.AMOUNT_PATTERN.sub(lambda match: f"{match.group(1)}REDACTED", masked)
        masked = cls.ACCOUNT_PATTERN.sub("[ACCOUNT-REDACTED]", masked)
        return masked

    @classmethod
    def _mask_value(cls, value: Any):
        if isinstance(value, str):
            return cls._mask_text(value)
        return cls._mask_text(str(value))

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, dict):
            record.args = {key: self._mask_value(value) for key, value in record.args.items()}
        elif isinstance(record.args, tuple):
            record.args = tuple(self._mask_value(value) for value in record.args)

        if not isinstance(record.msg, str):
            record.msg = str(record.msg)

        record.msg = self._mask_text(record.msg)
        record.msg = self._mask_text(record.getMessage())
        record.args = ()
        return True
