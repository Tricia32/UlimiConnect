"""Middleware that adds defense-in-depth for Django admin paths.

Even though Nginx should block unlisted IPs at the reverse-proxy layer,
this middleware provides an additional check: **authenticated** users who
are not staff receive a 404 (not 403, to avoid confirming the endpoint).

Anonymous requests are **not** blocked here so ``contrib.admin`` can
redirect to ``/admin/login/`` as usual. (JWT/API auth does not set the
Django session cookie, so ``/admin/`` often sees an anonymous user.)
"""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse


ADMIN_PATH_PREFIX = "/admin/"
ADMIN_LOGIN_PATH = "/admin/login/"


class AdminSecurityMiddleware:
    """Block non-staff requests to Django admin, except the login page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        path = request.path_info

        if path.startswith(ADMIN_PATH_PREFIX) and path != ADMIN_LOGIN_PATH:
            if request.user.is_authenticated and not request.user.is_staff:
                raise Http404("Page not found")

        response = self.get_response(request)

        if path.startswith(ADMIN_PATH_PREFIX):
            response["X-Robots-Tag"] = "noindex, nofollow"
            response["Cache-Control"] = "no-store, no-cache, must-revalidate"

        return response
