import logging

import requests

from monitoring_kit.exceptions import PrometheusUnavailableError

from .base import BasePrometheusBackend

logger = logging.getLogger(__name__)


class PrometheusBackend(BasePrometheusBackend):
    def __init__(self, alias=None, *, url, timeout=120.0):
        super().__init__(alias=alias)

        self.url = url.rstrip('/')
        self.timeout = timeout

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

    def query_range(self, expression, start, end, step):
        params = {
            'query': expression,
            'start': start,
            'end': end,
            'step': step,
        }

        data = self.get('query_range', params)
        return data['result']

    def active_targets(self):
        params = {
            'state': 'active',
        }

        data = self.get('targets', params)
        return data['activeTargets']
