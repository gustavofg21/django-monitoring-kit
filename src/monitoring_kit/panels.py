import json
import math
import time
from string import Template
from typing import Any

from . import conf, dashboard
from .clients import PrometheusClient
from .utils import finite_float

RANGES = {
    '15m': 15 * 60,
    '1h': 60 * 60,
    '6h': 6 * 60 * 60,
    '24h': 24 * 60 * 60,
    '7d': 7 * 24 * 60 * 60,
}


def _render(expression: str, **values: str | int) -> str:
    """Substitui as variáveis de uma expressão do dashboard.

    O filtro de job vem sempre das configurações do projeto; sem um job definido, casa com qualquer um.

    Args:
        expression: Consulta PromQL com as variáveis a substituir.
        values: Valores das demais variáveis usadas pela consulta.
    """
    job = conf.get('PROMETHEUS_JOB')
    job_matcher = f'job={json.dumps(job)}' if job else 'job=~".*"'

    return Template(expression).substitute(job=job_matcher, **values)


def stats() -> list[dict[str, Any]]:
    """Retorna o valor atual de cada indicador do dashboard.

    Só o primeiro resultado de cada consulta é usado. O valor é nulo se não houver amostras ou se ele não for finito.
    A situação é nula sem valor ou sem limiares; um valor igual ao limiar já o atinge.
    """
    client = PrometheusClient()
    definitions = dashboard.load()['stats']

    results = client.query_many([_render(stat['expression']) for stat in definitions])
    items = []

    for stat, result in zip(definitions, results, strict=True):
        value = None

        if result:
            raw = result[0]['value'][1]
            value = finite_float(raw)

        warning = stat.get('warning')
        critical = stat.get('critical')
        status = None

        if value is not None and warning is not None:
            # Com o crítico abaixo do aviso, o indicador piora ao cair: inverter o sinal unifica a comparação.
            sign = 1 if critical > warning else -1

            if value * sign >= critical * sign:
                status = 'critical'
            elif value * sign >= warning * sign:
                status = 'warning'
            else:
                status = 'ok'

        items.append(
            {
                'key': stat['key'],
                'label': stat['label'],
                'unit': stat['unit'],
                'value': value,
                'warning': warning,
                'critical': critical,
                'status': status,
            }
        )

    return items


def targets() -> list[dict[str, Any]]:
    """Retorna os alvos ativos do Prometheus e a saúde da última coleta de cada um.

    Com um job definido nas configurações, os alvos dos demais são omitidos.
    """
    active_targets = PrometheusClient().active_targets()

    job = conf.get('PROMETHEUS_JOB')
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


def alerts() -> list[dict[str, Any]]:
    """Retorna os alertas ativos do Prometheus, com os disparados antes dos pendentes.

    Com um job definido nas configurações, os alertas dos demais são omitidos. Os sem o rótulo ``job`` são mantidos:
    regras que agregam métricas o descartam, e esconder um alerta é pior do que exibir um a mais.
    """
    active_alerts = PrometheusClient().alerts()

    job = conf.get('PROMETHEUS_JOB')
    items = []

    for alert in active_alerts:
        labels = alert['labels']

        if job and labels.get('job', job) != job:
            continue

        annotations = alert.get('annotations', {})

        items.append(
            {
                'name': labels.get('alertname', ''),
                'severity': labels.get('severity'),
                'state': alert['state'],
                'summary': annotations.get('summary', ''),
                'description': annotations.get('description', ''),
                'active_since': alert.get('activeAt') or None,
                'labels': labels,
            }
        )

    items.sort(key=lambda item: (item['state'] != 'firing', item['name']))

    return items


def tables(range_key: str, limit: int) -> dict[str, Any]:
    """Retorna os rankings do dashboard em um período.

    Sem rotas de autenticação configuradas, as tabelas que dependem delas são omitidas. Os valores que não são tempos em
    segundos são arredondados, e linhas com valor ausente, zero ou negativo são descartadas.

    Args:
        range_key: Período consultado, uma das chaves de ``RANGES``.
        limit: Máximo de linhas em cada tabela.
    """
    client = PrometheusClient()

    window = f'{RANGES[range_key]}s'
    definitions = dashboard.load()['tables']

    auth_views = conf.get('AUTH_VIEWS')
    auth_matcher = json.dumps('|'.join(auth_views))

    if not auth_views:
        definitions = [
            table for table in definitions if 'auth_views' not in Template(table['expression']).get_identifiers()
        ]

    expressions = [
        _render(table['expression'], window=window, auth_views=auth_matcher, limit=limit) for table in definitions
    ]

    results = client.query_many(expressions)
    items = []

    for table, result in zip(definitions, results, strict=True):
        rows = []

        for entry in result:
            metric = entry['metric']
            value = finite_float(entry['value'][1])

            if value is not None and table['unit'] != 's':
                value = round(value)

            if not value or value < 0:
                continue

            rows.append(
                {
                    'name': metric.get(table['name'], ''),
                    'method': metric.get('method'),
                    'status': metric.get('status'),
                    'value': value,
                }
            )

        rows.sort(key=lambda row: row['value'], reverse=True)

        items.append(
            {
                'key': table['key'],
                'title': table['title'],
                'description': table['description'],
                'unit': table['unit'],
                'name_label': table['name_label'],
                'value_label': table['value_label'],
                'rows': rows[:limit],
            }
        )

    return {'range': range_key, 'tables': items}


def series(range_key: str, max_points: int) -> dict[str, Any]:
    """Retorna as séries temporais dos painéis em um período.

    O intervalo entre os pontos nunca fica abaixo do intervalo de coleta. Pontos com valor não finito são omitidos.

    Args:
        range_key: Período consultado, uma das chaves de ``RANGES``.
        max_points: Quantidade aproximada de pontos de cada série, no máximo.
    """
    client = PrometheusClient()

    end = int(time.time())
    seconds = RANGES[range_key]
    start = end - seconds

    interval = conf.get('SCRAPE_INTERVAL')
    step = max(interval, math.ceil(seconds / max_points))
    # O rate() precisa de ao menos duas amostras na janela; quatro intervalos toleram coletas perdidas.
    window = f'{max(interval, step) * 4}s'

    definitions = dashboard.load()['panels']
    expressions = [_render(item['expression'], window=window) for panel in definitions for item in panel['series']]
    results = iter(client.query_range_many(expressions, start, end, step))

    panels = []

    for panel in definitions:
        lines = []
        entries = ((item, entry) for item in panel['series'] for entry in next(results))

        for item, entry in entries:
            label = item.get('label')
            name = entry['metric'].get(label, '') if label else item['name']
            points = [
                {'time': int(timestamp), 'value': value}
                for timestamp, raw in entry['values']
                if (value := finite_float(raw)) is not None
            ]

            lines.append({'name': name, 'points': points})

        panels.append(
            {
                'key': panel['key'],
                'title': panel['title'],
                'description': panel['description'],
                'unit': panel['unit'],
                'series': lines,
            }
        )

    return {'range': range_key, 'step': step, 'panels': panels}
