"""
DRF permission classes enforcing role-based access control (RBAC) in VECTRA.
Authorisation is derived from live database group membership on each request.
"""

from rest_framework.permissions import BasePermission
from accounts.roles import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_TECHNICIAN,
    get_user_role,
)


class HasApplicationRole(BasePermission):
    """
    Grants access only if the user is authenticated, active,
    and has exactly one recognized application role.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        return get_user_role(user) is not None


class IsAdmin(BasePermission):
    """
    Grants access only to users with the Admin role.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        return get_user_role(user) == ROLE_ADMIN


class IsAuditorOrAdmin(BasePermission):
    """
    Grants access to Auditor and Admin roles.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        role = get_user_role(user)
        return role in (ROLE_AUDITOR, ROLE_ADMIN)


class IsTechnicianOrAdmin(BasePermission):
    """
    Grants access to Technician and Admin roles.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        role = get_user_role(user)
        return role in (ROLE_TECHNICIAN, ROLE_ADMIN)
