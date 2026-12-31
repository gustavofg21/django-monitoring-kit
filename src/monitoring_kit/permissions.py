from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from . import conf

if TYPE_CHECKING:
    from rest_framework.views import APIView


class HasMonitoringPermission(BasePermission):
    """Libera usuários autenticados com a permissão exigida pelo projeto. Superusuários ativos sempre têm acesso."""

    def has_permission(self, request: Request, view: 'APIView') -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.has_perm(conf.get('REQUIRED_PERMISSION')))  # pyright: ignore[reportAttributeAccessIssue]
