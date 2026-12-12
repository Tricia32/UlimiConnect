from django.http import JsonResponse


class HealthCheckMiddleware:
    """Short-circuit /healthz/ probes before SSL redirect and ALLOWED_HOSTS checks."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path in ("/healthz", "/healthz/"):
            return JsonResponse({"status": "ok"})
        return self.get_response(request)
