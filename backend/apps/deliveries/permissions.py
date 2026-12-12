"""Who may use the operations workspace.

- System administrators have full access.
- Extension officers need to be authorised: an administrator adds them to the
  ``operations_officers`` group (``POST /api/v1/operations/officers/``). Authorised officers see deliveries in their own district,
  and deliveries they created, and can act for farmers with recorded consent.
- Every other role, including moderators, buyers and drivers, has no access to the
  workspace. Farmers and drivers keep using ``/api/v1/deliveries/`` from the app.
"""
from __future__ import annotations

from rest_framework.permissions import BasePermission

OPERATIONS_OFFICER_GROUP = "operations_officers"

ACCESS_ADMIN = "admin"
ACCESS_OFFICER = "officer"


def operations_access(user) -> str | None:
    if not user or not getattr(user, "is_authenticated", False) or not user.is_active:
        return None
    if user.role == "system_admin":
        return ACCESS_ADMIN
    if user.role == "camp_extension_officer" and user.groups.filter(name=OPERATIONS_OFFICER_GROUP).exists():
        return ACCESS_OFFICER
    return None


def is_operations_admin(user) -> bool:
    return operations_access(user) == ACCESS_ADMIN


class HasOperationsAccess(BasePermission):
    message = "You are not authorised to use the operations workspace. Ask a system administrator for access."

    def has_permission(self, request, view):
        access = operations_access(request.user)
        request.operations_access = access
        return access is not None


class IsOperationsAdmin(BasePermission):
    message = "Only system administrators can do this."

    def has_permission(self, request, view):
        return is_operations_admin(request.user)


class ReadOnlyForOfficers(BasePermission):
    """Officers may read; only administrators may write."""

    message = "Only system administrators can change these records."

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return operations_access(request.user) is not None
        return is_operations_admin(request.user)
