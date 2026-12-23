import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from string import Template

from . import conf, dashboard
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


def _job_matcher():
    job = conf.get('JOB')

    if not job:
        return 'job=~".*"'

    return f'job={json.dumps(job)}'


def _render(expression, **values):
    return Template(expression).substitute(job=_job_matcher(), **values)


def _tables():
    tables = dashboard.load().tables

    if conf.get('AUTH_VIEWS'):
        return tables

    return tuple(table for table in tables if 'auth_views' not in Template(table.expression).get_identifiers())


def _number(raw):
    value = float(raw)

    if not math.isfinite(value):
        return None

    return value


def stats():
    client = clients.default
    definitions = dashboard.load().stats

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(client.query, _render(stat.expression)) for stat in definitions]

    items = []

    for stat, future in zip(definitions, futures, strict=True):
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

    definitions = dashboard.load().panels
    futures = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for panel in definitions:
            futures[panel.key] = [
                executor.submit(client.query_range, _render(item.expression, window=window), start, end, step)
                for item in panel.series
            ]

    panels = []

    for panel in definitions:
        lines = []

        for item, future in zip(panel.series, futures[panel.key], strict=True):
            entries = future.result()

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
