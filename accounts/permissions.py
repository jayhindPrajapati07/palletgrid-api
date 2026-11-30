"""Role checks used by every protected view.

The UI hides what a role cannot use, but these classes are the real gate:
a request with the wrong role gets HTTP 403 regardless of what the UI shows.
"""

from rest_framework.permissions import BasePermission

from .models import Role


class HasRole(BasePermission):
    allowed_roles: tuple[str, ...] = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


class IsAdmin(HasRole):
    allowed_roles = (Role.ADMIN,)


class IsAuditorOrAdmin(HasRole):
    allowed_roles = (Role.AUDITOR, Role.ADMIN)


class IsTechnicianOrAdmin(HasRole):
    allowed_roles = (Role.TECHNICIAN, Role.ADMIN)
