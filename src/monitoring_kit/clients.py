from django.conf import settings
from django.utils.module_loading import import_string

from .exceptions import InvalidPrometheusClient, PrometheusClientDoesNotExist

DEFAULT_CLIENT_ALIAS = 'default'
DEFAULT_CLIENT_BACKEND = 'monitoring_kit.backends.http.PrometheusBackend'


class PrometheusClientsHandler:
    def __getitem__(self, alias):
        return self.create_client(alias)

    @property
    def default(self):
        return self[DEFAULT_CLIENT_ALIAS]

    @property
    def settings(self):
        return getattr(settings, 'PROMETHEUS_CLIENTS', {})

    def create_client(self, alias):
        try:
            config = self.settings[alias]
        except KeyError:
            raise PrometheusClientDoesNotExist(alias=alias) from None

        options = config.get('OPTIONS', {})

        if 'alias' in options:
            raise InvalidPrometheusClient("OPTIONS must not define 'alias'.", alias=alias)

        backend_path = config.get('BACKEND', DEFAULT_CLIENT_BACKEND)

        try:
            backend_class = import_string(backend_path)
        except ImportError as error:
            raise InvalidPrometheusClient(f'Could not find BACKEND {backend_path!r}: {error}', alias=alias) from error

        return backend_class(alias=alias, **options)


clients = PrometheusClientsHandler()
