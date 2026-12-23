import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from string import Template

from . import conf
from .clients import clients

RANGES = {
    '15m': 15 * 60,
    '1h': 60 * 60,
    '6h': 6 * 60 * 60,
    '24h': 24 * 60 * 60,
    '7d': 7 * 24 * 60 * 60,
}

MAX_POINTS = 120
MIN_STEP = 15
MIN_RATE_WINDOW = 60
MAX_WORKERS = 8
TABLE_ROWS = 10

REQUESTS_5XX = 'rate(django_http_responses_total_by_status_total{$job, status=~"5.."}[$window])'


@dataclass(frozen=True)
class Series:
    name: str
    expression: str
    label: str | None = None


@dataclass(frozen=True)
class Panel:
    key: str
    title: str
    description: str
    unit: str
    series: tuple[Series, ...]


@dataclass(frozen=True)
class Stat:
    key: str
    label: str
    unit: str
    expression: str


@dataclass(frozen=True)
class Table:
    key: str
    title: str
    description: str
    unit: str
    name: str
    name_label: str
    value_label: str
    expression: str


PANELS = (
    Panel(
        key='requests',
        title='Requisições',
        description='Requisições recebidas pela API por segundo e as que terminaram em erro 5xx.',
        unit='req/s',
        series=(
            Series(
                'Requisições',
                'sum(rate(django_http_requests_total_by_method_total{$job}[$window]))',
            ),
            Series(
                'Erros 5xx',
                f'sum({REQUESTS_5XX}) or vector(0)',
            ),
        ),
    ),
    Panel(
        key='status',
        title='Respostas por status',
        description='Respostas da API por segundo, agrupadas pelo código HTTP.',
        unit='resp/s',
        series=(
            Series(
                '',
                'sum by (status) (rate(django_http_responses_total_by_status_total{$job}[$window]))',
                'status',
            ),
        ),
    ),
    Panel(
        key='latency',
        title='Latência das requisições',
        description='Percentis do tempo de resposta da API, incluindo os middlewares.',
        unit='s',
        series=tuple(
            Series(
                f'p{percentile}',
                'histogram_quantile('
                f'{percentile / 100}, '
                'sum by (le) (rate(django_http_requests_latency_including_middlewares_seconds_bucket{$job}[$window])))',
            )
            for percentile in (50, 95, 99)
        ),
    ),
    Panel(
        key='database_queries',
        title='Consultas ao banco',
        description='Consultas SQL executadas pela API por segundo e as que falharam.',
        unit='consultas/s',
        series=(
            Series(
                'Consultas',
                'sum(rate(django_db_execute_total{$job}[$window]))',
            ),
            Series(
                'Erros',
                'sum(rate(django_db_errors_total{$job}[$window])) or vector(0)',
            ),
        ),
    ),
    Panel(
        key='database_latency',
        title='Latência do banco',
        description='Percentis do tempo das consultas SQL.',
        unit='s',
        series=tuple(
            Series(
                f'p{percentile}',
                'histogram_quantile('
                f'{percentile / 100}, '
                'sum by (le) (rate(django_db_query_duration_seconds_bucket{$job}[$window])))',
            )
            for percentile in (50, 95, 99)
        ),
    ),
    Panel(
        key='database_connections',
        title='Conexões ao banco',
        description='Novas conexões abertas com o banco de dados por segundo.',
        unit='conexões/s',
        series=(
            Series(
                'Novas conexões',
                'sum(rate(django_db_new_connections_total{$job}[$window])) or vector(0)',
            ),
        ),
    ),
    Panel(
        key='exceptions',
        title='Exceções',
        description='Exceções não tratadas pelas views da API, por segundo.',
        unit='exceções/s',
        series=(
            Series(
                'Exceções',
                'sum(rate(django_http_exceptions_total_by_type_total{$job}[$window])) or vector(0)',
            ),
        ),
    ),
    Panel(
        key='traffic',
        title='Volume de dados',
        description='Bytes recebidos nos corpos das requisições e enviados nas respostas, por segundo.',
        unit='B/s',
        series=(
            Series(
                'Recebido',
                'sum(rate(django_http_requests_body_total_bytes_sum{$job}[$window]))',
            ),
            Series(
                'Enviado',
                'sum(rate(django_http_responses_body_total_bytes_sum{$job}[$window]))',
            ),
        ),
    ),
)

STATS = (
    Stat(
        'requests',
        'Requisições',
        'req/s',
        'sum(rate(django_http_requests_total_by_method_total{$job}[5m]))',
    ),
    Stat(
        'error_ratio',
        'Erros 5xx',
        '%',
        f'100 * (sum({REQUESTS_5XX.replace("$window", "5m")}) or vector(0)) '
        '/ sum(rate(django_http_responses_total_by_status_total{$job}[5m]))',
    ),
    Stat(
        'latency_p95',
        'Latência p95',
        's',
        'histogram_quantile(0.95, sum by (le) (rate(django_http_requests_latency_including_middlewares_seconds_bucket{$job}[5m])))',
    ),
    Stat(
        'fast_requests',
        'Requisições rápidas',
        '%',
        '100 * sum(rate(django_http_requests_latency_including_middlewares_seconds_bucket{$job, le="0.25"}[5m])) '
        '/ sum(rate(django_http_requests_latency_including_middlewares_seconds_count{$job}[5m]))',
    ),
    Stat(
        'database_queries',
        'Consultas ao banco',
        'consultas/s',
        'sum(rate(django_db_execute_total{$job}[5m]))',
    ),
    Stat(
        'database_errors',
        'Erros no banco',
        'erros/s',
        'sum(rate(django_db_errors_total{$job}[5m])) or vector(0)',
    ),
)

EXCLUDE_SCRAPE = '$job, view!="prometheus-django-metrics"'

TABLES = (
    Table(
        key='slowest',
        title='Rotas mais lentas',
        description='Latência p95 por rota e método.',
        unit='s',
        name='view',
        name_label='Rota',
        value_label='p95',
        expression=(
            'topk(10, histogram_quantile(0.95, sum by (le, view, method) '
            f'(rate(django_http_requests_latency_seconds_by_view_method_bucket{{{EXCLUDE_SCRAPE}}}[$window]))))'
        ),
    ),
    Table(
        key='busiest',
        title='Rotas mais usadas',
        description='Requisições recebidas por rota e método.',
        unit='requisições',
        name='view',
        name_label='Rota',
        value_label='Requisições',
        expression=(
            'topk(10, sum by (view, method) '
            f'(increase(django_http_requests_total_by_view_transport_method_total{{{EXCLUDE_SCRAPE}}}[$window])))'
        ),
    ),
    Table(
        key='errors',
        title='Rotas com erros',
        description='Respostas 4xx (exceto 401 e 403) e 5xx por rota, método e status.',
        unit='respostas',
        name='view',
        name_label='Rota',
        value_label='Respostas',
        expression=(
            'topk(10, sum by (view, method, status) (increase(django_http_responses_total_by_status_view_method_total'
            f'{{{EXCLUDE_SCRAPE}, status=~"[45]..", status!~"401|403"}}[$window])))'
        ),
    ),
    Table(
        key='denied',
        title='Acessos negados',
        description='Respostas 401 e 403 por rota, método e status.',
        unit='respostas',
        name='view',
        name_label='Rota',
        value_label='Respostas',
        expression=(
            'topk(10, sum by (view, method, status) (increase(django_http_responses_total_by_status_view_method_total'
            f'{{{EXCLUDE_SCRAPE}, status=~"401|403"}}[$window])))'
        ),
    ),
    Table(
        key='exceptions_type',
        title='Exceções por tipo',
        description='Exceções não tratadas pelas views, agrupadas pelo tipo.',
        unit='exceções',
        name='type',
        name_label='Exceção',
        value_label='Ocorrências',
        expression='topk(10, sum by (type) (increase(django_http_exceptions_total_by_type_total{$job}[$window])))',
    ),
    Table(
        key='exceptions_view',
        title='Exceções por rota',
        description='Exceções não tratadas, agrupadas pela rota que as lançou.',
        unit='exceções',
        name='view',
        name_label='Rota',
        value_label='Ocorrências',
        expression='topk(10, sum by (view) (increase(django_http_exceptions_total_by_view_total{$job}[$window])))',
    ),
)


AUTH_TABLE = Table(
    key='auth',
    title='Autenticação e admin',
    description='Rotas de login e telas do admin, por método e status.',
    unit='respostas',
    name='view',
    name_label='Rota',
    value_label='Respostas',
    expression=(
        'topk(10, sum by (view, method, status) (increase(django_http_responses_total_by_status_view_method_total'
        '{$job, view=~$auth_views}[$window])))'
    ),
)


def _job_matcher():
    job = conf.get('JOB')

    if not job:
        return 'job=~".*"'

    return f'job={json.dumps(job)}'


def _render(expression, **values):
    return Template(expression).substitute(job=_job_matcher(), **values)


def _tables():
    views = conf.get('AUTH_VIEWS')

    if not views:
        return TABLES

    return (*TABLES, AUTH_TABLE)


def _number(raw):
    value = float(raw)

    if not math.isfinite(value):
        return None

    return value


def stats():
    client = clients.default

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(client.query, _render(stat.expression)) for stat in STATS]

    items = []

    for stat, future in zip(STATS, futures, strict=True):
        result = future.result()
        value = None

        if result:
            raw = result[0]['value'][1]
            value = _number(raw)

        items.append(
            {
                'key': stat.key,
                'label': stat.label,
                'unit': stat.unit,
                'value': value,
            }
        )

    return items


def targets():
    active_targets = clients.default.active_targets()

    job = conf.get('JOB')

    items = []

    for target in active_targets:
        labels = target['labels']

        if job and labels.get('job') != job:
            continue

        items.append(
            {
                'job': labels.get('job', ''),
                'instance': labels.get('instance', ''),
                'health': target['health'],
                'last_scrape': target.get('lastScrape') or None,
                'last_scrape_seconds': target.get('lastScrapeDuration'),
                'last_error': target.get('lastError', ''),
            }
        )

    return items


def tables(range_key):
    client = clients.default

    window = f'{RANGES[range_key]}s'
    definitions = _tables()
    auth_views = json.dumps('|'.join(conf.get('AUTH_VIEWS')))

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(client.query, _render(table.expression, window=window, auth_views=auth_views))
            for table in definitions
        ]

    items = []

    for table, future in zip(definitions, futures, strict=True):
        rows = []

        for entry in future.result():
            metric = entry['metric']
            value = _number(entry['value'][1])

            if value is not None and table.unit != 's':
                value = round(value)

            if not value or value < 0:
                continue

            rows.append(
                {
                    'name': metric.get(table.name, ''),
                    'method': metric.get('method'),
                    'status': metric.get('status'),
                    'value': value,
                }
            )

        rows.sort(key=lambda row: row['value'], reverse=True)

        items.append(
            {
                'key': table.key,
                'title': table.title,
                'description': table.description,
                'unit': table.unit,
                'name_label': table.name_label,
                'value_label': table.value_label,
                'rows': rows[:TABLE_ROWS],
            }
        )

    return {'range': range_key, 'tables': items}


def series(range_key):
    client = clients.default

    end = int(time.time())
    seconds = RANGES[range_key]
    start = end - seconds

    step = max(MIN_STEP, seconds // MAX_POINTS)
    window = f'{max(MIN_RATE_WINDOW, step * 4)}s'

    futures = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for panel in PANELS:
            for item in panel.series:
                expression = _render(item.expression, window=window)
                futures[panel.key, item.name] = executor.submit(client.query_range, expression, start, end, step)

    panels = []

    for panel in PANELS:
        lines = []

        for item in panel.series:
            entries = futures[panel.key, item.name].result()

            for entry in entries:
                name = item.name

                if item.label:
                    name = entry['metric'].get(item.label, '')

                points = []

                for timestamp, raw in entry['values']:
                    value = _number(raw)

                    if value is None:
                        continue

                    points.append({'time': int(timestamp), 'value': value})

                lines.append({'name': name, 'points': points})

        panels.append(
            {
                'key': panel.key,
                'title': panel.title,
                'description': panel.description,
                'unit': panel.unit,
                'series': lines,
            }
        )

    return {'range': range_key, 'step': step, 'panels': panels}
