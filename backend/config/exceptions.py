from __future__ import annotations

import json
import logging
import traceback
from typing import Any

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler
from utils.domain_errors import ConflictError, DomainError, ResourceNotFoundError, WorkflowStateError

logger = logging.getLogger("apps.exceptions")

HTTP_CODE_MAP = {
    status.HTTP_400_BAD_REQUEST: "VALIDATION_ERROR",
    status.HTTP_401_UNAUTHORIZED: "AUTHENTICATION_REQUIRED",
    status.HTTP_403_FORBIDDEN: "PERMISSION_DENIED",
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_409_CONFLICT: "CONFLICT",
    status.HTTP_423_LOCKED: "ACCOUNT_LOCKED",
    status.HTTP_429_TOO_MANY_REQUESTS: "RATE_LIMIT_EXCEEDED",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "INTERNAL_SERVER_ERROR",
}

DOMAIN_STATUS_MAP = {
    ConflictError: status.HTTP_409_CONFLICT,
    WorkflowStateError: status.HTTP_409_CONFLICT,
    ResourceNotFoundError: status.HTTP_404_NOT_FOUND,
    DomainError: status.HTTP_400_BAD_REQUEST,
}


def _request_id_from_request(request) -> str | None:
    return getattr(request, "request_id", None) or request.META.get("HTTP_X_REQUEST_ID")


def _error_message_for_status(status_code: int, default_message: str | None = None) -> str:
    if default_message:
        return default_message
    if status_code == status.HTTP_400_BAD_REQUEST:
        return "Validation failed"
    if status_code == status.HTTP_401_UNAUTHORIZED:
        return "Authentication required"
    if status_code == status.HTTP_403_FORBIDDEN:
        return "Permission denied"
    if status_code == status.HTTP_404_NOT_FOUND:
        return "Resource not found"
    if status_code == status.HTTP_409_CONFLICT:
        return "Conflict"
    if status_code == status.HTTP_423_LOCKED:
        return "Resource locked"
    if status_code == status.HTTP_429_TOO_MANY_REQUESTS:
        return "Rate limit exceeded"
    return "Internal server error"


def _extract_details(data: Any) -> Any:
    if data is None:
        return None
    if isinstance(data, dict) and "detail" in data and len(data) == 1:
        return None
    if isinstance(data, dict):
        return data
    return {"raw": data}


def _extract_message(data: Any) -> str | None:
    if data is None:
        return None
    if isinstance(data, dict):
        detail_value = data.get("detail")
        if detail_value is not None:
            return str(detail_value)

        if len(data) == 1:
            only_value = next(iter(data.values()))
            if isinstance(only_value, (list, tuple)) and only_value:
                return str(only_value[0])
            if only_value is not None:
                return str(only_value)

        return None
    if isinstance(data, (list, tuple)) and data:
        return str(data[0])
    return str(data)


def _domain_status(exc: DomainError) -> int:
    for exc_type, status_code in DOMAIN_STATUS_MAP.items():
        if isinstance(exc, exc_type):
            return status_code
    return status.HTTP_400_BAD_REQUEST


def custom_exception_handler(exc, context):
    request = context.get("request")
    response = exception_handler(exc, context)

    if response is None:
        if isinstance(exc, DomainError):
            response = Response({"detail": str(exc)}, status=_domain_status(exc))
        else:
            response = Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    status_code = response.status_code
    if isinstance(exc, DomainError):
        code = getattr(exc, "code", "DOMAIN_ERROR")
    else:
        code = HTTP_CODE_MAP.get(status_code)
        if code is None:
            code = "INTERNAL_SERVER_ERROR" if status_code >= 500 else "VALIDATION_ERROR"

    response_data = response.data if hasattr(response, "data") else None
    if isinstance(response_data, dict) and isinstance(response_data.get("error"), str) and "message" in response_data:
        return response

    if isinstance(response_data, dict) and response_data.get("error") and {
        "code",
        "message",
        "details",
        "request_id",
    }.issubset(response_data["error"].keys()):
        return response

    message = _extract_message(response_data)

    request_id = _request_id_from_request(request) if request else None
    details = _extract_details(response_data)

    normalized_payload = {
        "error": {
            "code": code,
            "message": _error_message_for_status(status_code, message),
            "details": details,
            "request_id": request_id,
        }
    }
    response.data = normalized_payload

    if status_code >= 500:
        user_id = None
        if request is not None and hasattr(request, "user") and getattr(request.user, "is_authenticated", False):
            user_id = str(request.user.id)

        log_payload = {
            "event": "server_exception",
            "status_code": status_code,
            "request_path": request.path if request else None,
            "method": request.method if request else None,
            "user_id": user_id,
            "request_id": request_id,
            "error_code": code,
            "response": normalized_payload,
            "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)) if exc else None,
        }
        logger.error(json.dumps(log_payload), exc_info=True)

    return response
