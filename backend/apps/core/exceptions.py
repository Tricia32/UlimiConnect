"""Shared exceptions for Ulimi Connect."""


class ZIAMISConnectionError(Exception):
    """Raised when ZIAMIS API is unreachable or returns a non-2xx response."""


class ZIAMISValidationError(Exception):
    """Raised when ZIAMIS API returns a validation or data integrity error."""
