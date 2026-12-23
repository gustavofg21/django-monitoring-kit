import logging
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import requests

from . import conf
from .exceptions import InvalidMonitoringSettings, PrometheusUnavailableError

logger = logging.getLogger(__name__)

MAX_WORKERS = 8


class PrometheusClient:
    """Cliente da API HTTP do Prometheus definido em ``MONITORING_KIT['PROMETHEUS_URL']``."""

    def __init__(self):
        url = conf.get('PROMETHEUS_URL')

        if not url:
            raise InvalidMonitoringSettings("MONITORING_KIT['PROMETHEUS_URL'] is required.")

        self.url = url.rstrip('/')
        self.timeout = conf.get('PROMETHEUS_TIMEOUT')

    def get(self, path, params=None):
        url = f'{self.url}/api/v1/{path}'

        try:
            response = requests.get(url, params=params, timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            logger.warning('Prometheus request to %s failed: %s', path, exc)
            raise PrometheusUnavailableError from exc

        status = body.get('status')
        if status != 'success':
            error = body.get('error')
            logger.warning('Prometheus answered %s to %s: %s', status, path, error)
            raise PrometheusUnavailableError

        return body['data']

    def query(self, expression):
        params = {
            'query': expression,
        }

        data = self.get('query', params)
        return data['result']

    def query_many(self, expressions):
        """Executa as consultas em paralelo e retorna os resultados na ordem de ``expressions``."""
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            return list(executor.map(self.query, expressions))

    def query_range(self, expression, start, end, step):
        params = {
            'query': expression,
            'start': start,
            'end': end,
            'step': step,
        }

        data = self.get('query_range', params)
        return data['result']

    def query_range_many(self, expressions, start, end, step):
        """Como ``query_many``, para consultas ao longo do período de ``start`` a ``end``."""
        query = partial(self.query_range, start=start, end=end, step=step)

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            return list(executor.map(query, expressions))

    def active_targets(self):
        params = {
            'state': 'active',
        }

        data = self.get('targets', params)
        return data['activeTargets']
