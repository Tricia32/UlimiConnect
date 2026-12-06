"""Role-based permission classes for Ulimi Connect."""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

# Roles that run the platform (moderation, verification oversight, settings).
PLATFORM_STAFF_ROLES = {"moderator", "system_admin"}

# Roles that onboard and verify farmers in the field, plus platform staff.
FIELD_STAFF_ROLES = {"camp_extension_officer", *PLATFORM_STAFF_ROLES}

# Roles that can own a farmer profile and post produce listings.
FARMER_ROLES = {"farmer", "farmer_cooperative_leader"}


class RolePermissionBase(BasePermission):
    allowed_roles: set[str] = set()

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False

        role = getattr(user, "role", None)
        if isinstance(role, str):
            role = role.lower()
        return role in self.allowed_roles


class IsSystemAdmin(RolePermissionBase):
    allowed_roles = {"system_admin"}


class IsPlatformStaff(RolePermissionBase):
    """Moderators and system administrators."""

    allowed_roles = PLATFORM_STAFF_ROLES


class IsModerator(IsPlatformStaff):
    pass


class IsCampExtensionOfficer(RolePermissionBase):
    """Extension officers onboard and verify farmers. Platform staff inherit access."""

    allowed_roles = FIELD_STAFF_ROLES


class IsExtensionOfficer(IsCampExtensionOfficer):
    pass


class IsFieldStaff(IsCampExtensionOfficer):
    pass


class IsFarmer(RolePermissionBase):
    allowed_roles = {*FARMER_ROLES, "system_admin"}


class IsCooperativeLeader(RolePermissionBase):
    allowed_roles = {"farmer_cooperative_leader", "system_admin"}


class IsBuyer(RolePermissionBase):
    allowed_roles = {"buyer", "system_admin"}


class IsOwnerOrAdmin(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        return True

    def has_object_permission(self, request, view, obj):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.role == "system_admin":
            return True

        farmer = getattr(obj, "farmer", None)
        farmer_user = getattr(farmer, "user", None)
        return bool(farmer_user == user)


class IsVerifiedFarmer(BasePermission):
    message = "Your account is pending verification. Please wait for an extension officer to approve it."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.role != "farmer":
            return True
        farmer = getattr(user, "farmer_profile", None)
        if farmer is None:
            return True
        if farmer.is_verified:
            return True
        return False


class PasswordChangeNotRequired(BasePermission):
    message = "You must change your password before continuing."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return True
        if not getattr(user, "must_change_password", False):
            return True
        raise PermissionDenied(
            detail={
                "error": "password_change_required",
                "message": self.message,
            }
        )
