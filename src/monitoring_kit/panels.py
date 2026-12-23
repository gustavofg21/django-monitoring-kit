import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from string import Template

from . import conf, dashboard
from .clients import clients
from .utils import finite_float

MAX_WORKERS = 8

RANGES = {
    '15m': 15 * 60,
    '1h': 60 * 60,
    '6h': 6 * 60 * 60,
    '24h': 24 * 60 * 60,
    '7d': 7 * 24 * 60 * 60,
}


def _render(expression, **values):
    job = conf.get('PROMETHEUS_JOB')
    job_matcher = f'job={json.dumps(job)}' if job else 'job=~".*"'

    return Template(expression).substitute(job=job_matcher, **values)


def stats():
    client = clients.default
    definitions = dashboard.load()['stats']

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(client.query, _render(stat['expression'])) for stat in definitions]

    items = []

    for stat, future in zip(definitions, futures, strict=True):
        result = future.result()
        value = None

        if result:
            raw = result[0]['value'][1]
            value = finite_float(raw)

        items.append(
            {
                'key': stat['key'],
                'label': stat['label'],
                'unit': stat['unit'],
                'value': value,
            }
        )

    return items


def targets():
    active_targets = clients.default.active_targets()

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


def tables(range_key, limit):
    client = clients.default

    window = f'{RANGES[range_key]}s'
    definitions = dashboard.load()['tables']
    auth_views = conf.get('AUTH_VIEWS')

    if not auth_views:
        definitions = [
            table for table in definitions if 'auth_views' not in Template(table['expression']).get_identifiers()
        ]

    auth_matcher = json.dumps('|'.join(auth_views))

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(
                client.query,
                _render(table['expression'], window=window, auth_views=auth_matcher, limit=limit),
            )
            for table in definitions
        ]

    items = []

    for table, future in zip(definitions, futures, strict=True):
        rows = []

        for entry in future.result():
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


def series(range_key, max_points):
    client = clients.default

    end = int(time.time())
    seconds = RANGES[range_key]
    start = end - seconds

    interval = conf.get('SCRAPE_INTERVAL')
    step = max(interval, math.ceil(seconds / max_points))
    # O rate() precisa de ao menos duas amostras na janela; quatro intervalos toleram coletas perdidas.
    window = f'{max(interval, step) * 4}s'

    definitions = dashboard.load()['panels']

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            [
                (
                    item,
                    executor.submit(client.query_range, _render(item['expression'], window=window), start, end, step),
                )
                for item in panel['series']
            ]
            for panel in definitions
        ]

    panels = []

    for panel, queries in zip(definitions, futures, strict=True):
        lines = []
        results = ((item, entry) for item, future in queries for entry in future.result())

        for item, entry in results:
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
