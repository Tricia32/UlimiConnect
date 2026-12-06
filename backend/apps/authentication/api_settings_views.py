"""Miscellaneous authenticated settings endpoints (RBAC matrix, security)."""

from __future__ import annotations

import inspect
from typing import Any

from importlib import import_module

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.authentication.models import ROLE_CHOICES, UserPreference
from apps.authentication.permissions import RolePermissionBase

import apps.authentication.permissions as permission_module

api_utils = import_module("utils.api")


class SecuritySettingsView(APIView):
    """GET/PATCH `/settings/security/` — account lock state + OTP 2FA toggle."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        prefs, _created = UserPreference.objects.get_or_create(user=request.user)
        payload = {
            "must_change_password": getattr(request.user, "must_change_password", False),
            "last_login": getattr(request.user, "last_login", None),
            "last_login_ip": getattr(request.user, "last_login_ip", "") or "",
            "failed_login_attempts": int(getattr(request.user, "failed_login_attempts", 0)),
            "locked_until": getattr(request.user, "locked_until", None),
            "two_factor_enabled": prefs.two_factor_enabled,
        }
        return api_utils.data_response(payload)

    def patch(self, request):
        extras = set(request.data.keys()) - {"two_factor_enabled"}
        if extras:
            return api_utils.detail_response(f"Unsupported fields: {sorted(extras)}", 400)

        prefs, _created = UserPreference.objects.get_or_create(user=request.user)
        if "two_factor_enabled" in request.data:
            prefs.two_factor_enabled = bool(request.data["two_factor_enabled"])
            prefs.save(update_fields=["two_factor_enabled", "updated_at"])
        return self.get(request)


class PermissionsMatrixView(APIView):
    """GET `/settings/permissions/` — static RBAC descriptors for ops consoles."""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _platform_staff_perm():
        return getattr(import_module("apps.authentication.permissions"), "IsPlatformStaff")

    def get_permissions(self):
        staff_permission = self._platform_staff_perm()
        return [IsAuthenticated(), staff_permission()]

    def get(self, request) -> Any:
        role_entries = [{"code": code, "label": str(label)} for code, label in ROLE_CHOICES]
        matrices: list[dict[str, Any]] = []

        # Collect RolePermissionBase subclasses programmatically for maintainability.
        for name, obj in inspect.getmembers(permission_module, inspect.isclass):
            if obj is RolePermissionBase or not issubclass(obj, RolePermissionBase):
                continue
            modules = getattr(inspect.getmodule(obj), "__name__", "")
            if not modules.endswith("apps.authentication.permissions"):
                continue
            allowed_raw = getattr(obj, "allowed_roles", set()) or set()
            matrices.append({"class": name, "allowed_roles": sorted(allowed_raw)})

        return api_utils.data_response(
            {"version": 1, "roles": role_entries, "permission_classes": sorted(matrices, key=lambda r: r["class"])}
        )
