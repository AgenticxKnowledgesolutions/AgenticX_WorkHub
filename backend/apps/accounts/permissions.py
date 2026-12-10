from rest_framework import permissions

MANAGEMENT_ROLES = ('director', 'admin')


def is_director_or_admin(user):
    """True for Director/Admin accounts (and Django superusers)."""
    return bool(
        user and user.is_authenticated
        and (user.is_superuser or getattr(user, 'role', None) in MANAGEMENT_ROLES)
    )


def hide_admin_attendance(user, qs, path='employee'):
    """Owner, 9 Dec 2026: the Admin sees everyone's attendance; nobody else (not even the Director)
    sees the Admin's. `path` leads from the queryset's model to the Employee."""
    if user and getattr(user, 'role', None) == 'director' and not user.is_superuser:
        return qs.exclude(**{f'{path}__user__role' if path else 'user__role': 'admin'})
    return qs


def get_employee(user):
    """The Employee profile linked to this login, or None."""
    return getattr(user, 'employee', None) if user and user.is_authenticated else None


class IsDirectorOrAdmin(permissions.BasePermission):
    message = 'Only Director or Admin can do this.'

    def has_permission(self, request, view):
        return is_director_or_admin(request.user)


class ReadAnyWriteDirectorOrAdmin(permissions.BasePermission):
    """Any logged-in user may read; only Director/Admin may change."""
    message = 'Only Director or Admin can change this.'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return is_director_or_admin(request.user)
