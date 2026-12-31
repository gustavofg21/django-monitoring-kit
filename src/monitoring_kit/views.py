from collections.abc import Callable
from functools import wraps

from django.utils.cache import patch_cache_control
from django.utils.decorators import method_decorator
from django.utils.module_loading import import_string
from django.views.decorators.cache import cache_page
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.renderers import BaseRenderer, BrowsableAPIRenderer
from rest_framework.request import Request
from rest_framework.response import Response

from . import conf, panels
from .serializers import (
    AlertSerializer,
    SeriesQuerySerializer,
    SeriesSerializer,
    StatSerializer,
    TablesQuerySerializer,
    TablesSerializer,
    TargetSerializer,
)


def cache_response(action_method: Callable[..., Response]) -> Callable[..., Response]:
    """Guarda a resposta de uma ação por ``CACHE_TIMEOUT`` segundos, compartilhada entre os usuários.

    A permissão continua sendo verificada em toda requisição, pois o DRF a confere antes de chamar a ação.
    """

    @wraps(action_method)
    def wrapper(self: viewsets.ViewSet, request: Request) -> Response:
        # Montado a cada requisição, porque a configuração pode mudar depois da importação.
        timeout = conf.get('CACHE_TIMEOUT')

        if not timeout:
            return action_method(self, request)

        decorator = method_decorator(cache_page(timeout, key_prefix='monitoring_kit'))
        response = decorator(action_method)(self, request)
        # Só depois do cache_page, que age na renderização e não guarda respostas privadas.
        response.add_post_render_callback(lambda rendered: patch_cache_control(rendered, private=True))

        return response

    return wrapper


@extend_schema_view(
    stats=extend_schema(
        request=None,
        responses=StatSerializer(many=True),
        description=(
            'Indicadores da API nos últimos 5 minutos, consultados no Prometheus. `value` é nulo quando ainda não '
            'há amostras, e `status` é nulo sem valor ou sem limiares. Restrito a quem tem permissão de ver o '
            'monitoramento.'
        ),
    ),
    targets=extend_schema(
        request=None,
        responses=TargetSerializer(many=True),
        description=(
            'Alvos que o Prometheus coleta e a saúde da última coleta. '
            'Restrito a quem tem permissão de ver o monitoramento.'
        ),
    ),
    alerts=extend_schema(
        request=None,
        responses=AlertSerializer(many=True),
        description=(
            'Alertas pendentes e disparados das regras do Prometheus. '
            'Restrito a quem tem permissão de ver o monitoramento.'
        ),
    ),
    series=extend_schema(
        parameters=[SeriesQuerySerializer],
        responses=SeriesSerializer,
        description=(
            'Séries temporais dos painéis de monitoramento no período `range` (`15m`, `1h`, `6h`, `24h` ou `7d`), '
            'com até cerca de `max_points` pontos, consultadas no Prometheus. Responde 503 `prometheus_unavailable` '
            'quando ele não responde. Restrito a quem tem permissão de ver o monitoramento.'
        ),
    ),
    tables=extend_schema(
        parameters=[TablesQuerySerializer],
        responses=TablesSerializer,
        description=(
            'Rankings das rotas e das exceções da API no período `range` (`15m`, `1h`, `6h`, `24h` ou `7d`): '
            'as `limit` maiores linhas de cada tabela, consultadas no Prometheus. Responde 503 '
            '`prometheus_unavailable` quando ele não responde. Restrito a quem tem permissão de ver o monitoramento.'
        ),
    ),
)
class MonitoringViewSet(viewsets.ViewSet):
    def get_permissions(self) -> list[BasePermission]:
        return [import_string(path)() for path in conf.get('PERMISSION_CLASSES')]

    def get_renderers(self) -> list[BaseRenderer]:
        # O HTML da browsable API traz o usuário e o token CSRF de quem o gerou, e o cache o entregaria a outros.
        return [renderer for renderer in super().get_renderers() if not isinstance(renderer, BrowsableAPIRenderer)]

    @action(detail=False, methods=['get'])
    @cache_response
    def stats(self, request: Request) -> Response:
        return Response(panels.stats())

    @action(detail=False, methods=['get'])
    @cache_response
    def targets(self, request: Request) -> Response:
        return Response(panels.targets())

    @action(detail=False, methods=['get'])
    @cache_response
    def alerts(self, request: Request) -> Response:
        return Response(panels.alerts())

    @action(detail=False, methods=['get'])
    @cache_response
    def series(self, request: Request) -> Response:
        query = SeriesQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        return Response(panels.series(query.validated_data['range'], query.validated_data['max_points']))

    @action(detail=False, methods=['get'])
    @cache_response
    def tables(self, request: Request) -> Response:
        query = TablesQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        return Response(panels.tables(query.validated_data['range'], query.validated_data['limit']))
