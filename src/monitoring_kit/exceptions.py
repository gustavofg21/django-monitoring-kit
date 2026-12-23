from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidMonitoringSettings(ImproperlyConfigured):
    """The ``MONITORING_KIT`` setting cannot be used.

    Raised when the application starts, and again on access if the setting changes at runtime.
    It is a configuration error: fix the settings module instead of catching it.
    """


class UnknownMonitoringSetting(InvalidMonitoringSettings):
    """``MONITORING_KIT`` has keys that the kit does not read, usually because of a typo.

    Ignoring them would silently apply the defaults: a misspelled ``JOB``, for instance,
    would add up the metrics of every application scraped by Prometheus.

    Attributes:
        keys: The unrecognized keys, sorted.
    """

    def __init__(self, keys, *, valid):
        self.keys = tuple(sorted(map(str, keys)))
        unknown = ', '.join(map(repr, self.keys))
        expected = ', '.join(map(repr, sorted(valid)))

        super().__init__(f'MONITORING_KIT has unknown keys: {unknown}. Valid keys are: {expected}.')


class PrometheusUnavailableError(APIException):
    """Prometheus did not answer, or answered with an error.

    DRF turns it into a 503 response with the ``prometheus_unavailable`` code. The cause is
    logged by the backend and is not sent to the client.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Não foi possível consultar o Prometheus.'
    default_code = 'prometheus_unavailable'


class InvalidPrometheusClient(ImproperlyConfigured):
    """An entry of ``PROMETHEUS_CLIENTS`` cannot be turned into a client."""

    def __init__(self, msg, *, alias=None):
        if alias is not None:
            msg = f'PROMETHEUS_CLIENTS[{alias!r}]: {msg}'

        super().__init__(msg)


class PrometheusClientDoesNotExist(InvalidPrometheusClient, KeyError):
    """``PROMETHEUS_CLIENTS`` has no entry for the requested alias."""

    def __init__(self, *, alias):
        super().__init__(f"The Prometheus client '{alias}' is not configured.")
