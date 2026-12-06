"""Payment request helpers for idempotency-aware endpoints."""

from __future__ import annotations


IDEMPOTENCY_HEADER = "HTTP_IDEMPOTENCY_KEY"


def extract_idempotency_key(request) -> str | None:
    """Return the client-provided idempotency key from request headers."""

    return request.META.get(IDEMPOTENCY_HEADER)


class IdempotencyKeyMiddleware:
    """Attach the parsed idempotency key to the request for downstream use."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.idempotency_key = extract_idempotency_key(request)
        return self.get_response(request)
