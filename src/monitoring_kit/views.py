from django.utils.module_loading import import_string
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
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

    @action(detail=False, methods=['get'])
    def stats(self, request: Request) -> Response:
        return Response(panels.stats())

    @action(detail=False, methods=['get'])
    def targets(self, request: Request) -> Response:
        return Response(panels.targets())

    @action(detail=False, methods=['get'])
    def alerts(self, request: Request) -> Response:
        return Response(panels.alerts())

    @action(detail=False, methods=['get'])
    def series(self, request: Request) -> Response:
        query = SeriesQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        return Response(panels.series(query.validated_data['range'], query.validated_data['max_points']))

    @action(detail=False, methods=['get'])
    def tables(self, request: Request) -> Response:
        query = TablesQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        return Response(panels.tables(query.validated_data['range'], query.validated_data['limit']))
