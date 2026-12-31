"""Acesso à API HTTP do Prometheus."""

import base64
import json
import logging
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

from . import conf
from .exceptions import InvalidMonitoringSettings, PrometheusUnavailableError

logger = logging.getLogger(__name__)

MAX_WORKERS = 8


class PrometheusClient:
    """Cliente da API HTTP do Prometheus configurado no projeto."""

    def __init__(self) -> None:
        url = conf.get('PROMETHEUS_URL')

        if not url:
            raise InvalidMonitoringSettings("MONITORING_KIT['PROMETHEUS_URL'] is required.")

        parts = urlsplit(url.rstrip('/'))
        self.headers: dict[str, str] = {}

        # O urllib não aceita usuário e senha na URL: eles viram o header de basic auth.
        if '@' in parts.netloc:
            credentials = f'{unquote(parts.username or "")}:{unquote(parts.password or "")}'
            token = base64.b64encode(credentials.encode('latin-1')).decode('ascii')
            self.headers['Authorization'] = f'Basic {token}'
            parts = parts._replace(netloc=parts.netloc.rpartition('@')[2])

        # Depois da URL, para um Authorization configurado prevalecer sobre o basic auth.
        self.headers.update(conf.get('PROMETHEUS_HEADERS'))
        self.url = parts.geturl()
        self.timeout = conf.get('PROMETHEUS_TIMEOUT')

    def get(self, path: str, params: Mapping[str, str | int] | None = None) -> Any:
        """Faz um GET na API do Prometheus e retorna os dados da resposta.

        Args:
            path: Recurso consultado, relativo à raiz da API.
            params: Parâmetros da query string.

        Raises:
            PrometheusUnavailableError: A requisição falhou, a resposta não é um JSON ou o Prometheus informou um erro.
        """
        url = f'{self.url}/api/v1/{path}'

        if params:
            url = f'{url}?{urlencode(params)}'

        try:
            request = Request(url)

            # Headers "unredirected" não são repassados a outro endereço em um redirect.
            for name, value in self.headers.items():
                request.add_unredirected_header(name, value)

            with urlopen(request, timeout=self.timeout) as response:
                body = json.load(response)
        except HTTPError as exc:
            # Em uma consulta recusada, o motivo vem no corpo da resposta, não no status.
            try:
                error = json.load(exc)['error']
            except (OSError, HTTPException, ValueError, KeyError, TypeError):
                error = exc.reason

            query = (params or {}).get('query')
            logger.warning('Prometheus answered HTTP %s to %s: %s (query: %s)', exc.code, path, error, query)
            raise PrometheusUnavailableError from exc
        except (OSError, HTTPException, ValueError) as exc:
            logger.warning('Prometheus request to %s failed: %s', path, exc)
            raise PrometheusUnavailableError from exc

        status = body.get('status')
        if status != 'success':
            error = body.get('error')
            logger.warning('Prometheus answered %s to %s: %s', status, path, error)
            raise PrometheusUnavailableError

        return body['data']

    def query(self, expression: str) -> list[dict[str, Any]]:
        """Executa uma consulta instantânea e retorna os resultados.

        Args:
            expression: Consulta PromQL.
        """
        params = {
            'query': expression,
        }

        data = self.get('query', params)
        return data['result']

    def query_many(self, expressions: Iterable[str]) -> list[list[dict[str, Any]]]:
        """Executa várias consultas instantâneas em paralelo e retorna os resultados na ordem recebida.

        Args:
            expressions: Consultas PromQL.
        """
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            return list(executor.map(self.query, expressions))

    def query_range(self, expression: str, start: int, end: int, step: int) -> list[dict[str, Any]]:
        """Executa uma consulta ao longo de um período e retorna os resultados.

        Args:
            expression: Consulta PromQL.
            start: Início do período, em timestamp Unix.
            end: Fim do período, em timestamp Unix.
            step: Segundos entre uma amostra e a próxima.
        """
        params = {
            'query': expression,
            'start': start,
            'end': end,
            'step': step,
        }

        data = self.get('query_range', params)
        return data['result']

    def query_range_many(
        self, expressions: Iterable[str], start: int, end: int, step: int
    ) -> list[list[dict[str, Any]]]:
        """Executa várias consultas de período em paralelo e retorna os resultados na ordem recebida.

        Args:
            expressions: Consultas PromQL.
            start: Início do período, em timestamp Unix.
            end: Fim do período, em timestamp Unix.
            step: Segundos entre uma amostra e a próxima.
        """
        query = partial(self.query_range, start=start, end=end, step=step)

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            return list(executor.map(query, expressions))

    def active_targets(self) -> list[dict[str, Any]]:
        """Retorna os alvos que o Prometheus está coletando."""
        params = {
            'state': 'active',
        }

        data = self.get('targets', params)
        return data['activeTargets']

    def alerts(self) -> list[dict[str, Any]]:
        """Retorna os alertas pendentes e disparados das regras do Prometheus."""
        data = self.get('alerts')
        return data['alerts']
