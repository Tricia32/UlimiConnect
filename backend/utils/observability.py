from __future__ import annotations

import logging
import time


logger = logging.getLogger("observability")


def record_metric(name: str, value: float = 1, **dimensions) -> None:
    payload = {
        "metric": name,
        "value": value,
        "dimensions": dimensions,
    }
    logger.info("metric=%s payload=%s", name, payload)


class RequestObservabilityMiddleware:
    """Emit request duration metrics and attach latency headers."""

    response_time_header = "X-Response-Time-ms"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        response = self.get_response(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response[self.response_time_header] = str(duration_ms)

        record_metric(
            "http_request.duration_ms",
            duration_ms,
            method=request.method,
            path=request.path,
            status_code=response.status_code,
            request_id=getattr(request, "request_id", None),
            user_id=getattr(getattr(request, "user", None), "id", None),
        )
        return response