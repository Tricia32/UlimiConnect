"""Custom DRF authentication enforcing first-login password updates."""
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError


class PasswordChangeRequired(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "password_change_required"
    default_detail = {
        "error": "password_change_required",
        "message": "You must change your password before continuing.",
    }


class EnforcedJWTAuthentication(JWTAuthentication):
    EXEMPT_PATH_SUFFIXES = (
        "/api/v1/auth/change-password/",
        "/api/v1/auth/logout/",
        "/api/v1/auth/me/",
        "/api/v1/settings/user-preferences/",
    )

    def authenticate(self, request):
        # If the view explicitly allows unauthenticated access, treat
        # invalid / expired tokens as anonymous rather than raising 401.
        # This prevents stale localStorage tokens from blocking public
        # endpoints like OTP request, password reset, etc.
        try:
            authenticated = super().authenticate(request)
        except (InvalidToken, TokenError, AuthenticationFailed):
            view = getattr(request, "parser_context", {}).get("view")
            if view and _view_allows_any(view):
                return None
            raise

        if not authenticated:
            return authenticated

        user, token = authenticated
        if getattr(user, "must_change_password", False):
            if not any(str(request.path).endswith(path) for path in self.EXEMPT_PATH_SUFFIXES):
                raise PasswordChangeRequired()
        return user, token


def _view_allows_any(view):
    """Return True if the view's permission_classes include AllowAny."""
    from rest_framework.permissions import AllowAny

    permission_classes = getattr(view, "permission_classes", [])
    for perm_class in permission_classes:
        perm = perm_class if isinstance(perm_class, type) else type(perm_class)
        if issubclass(perm, AllowAny):
            return True
    return False