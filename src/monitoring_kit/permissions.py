from rest_framework.permissions import BasePermission

from . import conf


class HasMonitoringPermission(BasePermission):
    """Libera usuários autenticados com a permissão exigida pelo projeto. Superusuários ativos sempre têm acesso."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.has_perm(conf.get('REQUIRED_PERMISSION')))  # pyright: ignore[reportAttributeAccessIssue]
