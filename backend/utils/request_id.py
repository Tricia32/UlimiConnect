from __future__ import annotations

import uuid


class RequestIDMiddleware:
    """Attach a stable request ID to every request/response cycle."""

    request_meta_key = "HTTP_X_REQUEST_ID"
    response_header = "X-Request-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.META.get(self.request_meta_key) or str(uuid.uuid4())
        request.META[self.request_meta_key] = request_id
        request.request_id = request_id

        response = self.get_response(request)
        response[self.response_header] = request_id
        return response