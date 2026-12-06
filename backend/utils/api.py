from __future__ import annotations

from rest_framework.response import Response


def data_response(data, status_code: int = 200) -> Response:
    return Response(data, status=status_code)


def no_content_response() -> Response:
    return Response(status=204)


def detail_response(message: str, status_code: int = 200, **extra) -> Response:
    payload = {"detail": message}
    if extra:
        payload.update(extra)
    return Response(payload, status=status_code)


__all__ = ["data_response", "detail_response", "no_content_response"]