"""
Centralized role definitions and helpers for VECTRA.
Roles are represented by standard Django Group models.
"""

from django.contrib.auth.models import Group

ROLE_ADMIN = "Admin"
ROLE_AUDITOR = "Auditor"
ROLE_TECHNICIAN = "Technician"

RECOGNIZED_ROLES = (ROLE_ADMIN, ROLE_AUDITOR, ROLE_TECHNICIAN)
MANAGEABLE_ROLES = (ROLE_AUDITOR, ROLE_TECHNICIAN)


def ensure_role_groups():
    """
    Idempotent helper to create the three recognized application role groups.
    Can be reused by migrations, tests, and seed commands.
    """
    groups = {}
    for role_name in RECOGNIZED_ROLES:
        group, _ = Group.objects.get_or_create(name=role_name)
        groups[role_name] = group
    return groups


def get_user_role(user):
    """
    Returns the single recognized application role name for the user.
    If the user has 0 or >1 recognized roles, returns None.
    Always queries the database group membership.
    """
    if not user or not user.is_authenticated:
        return None

    user_roles = list(
        user.groups.filter(name__in=RECOGNIZED_ROLES).values_list("name", flat=True)
    )
    if len(user_roles) == 1:
        return user_roles[0]
    return None
