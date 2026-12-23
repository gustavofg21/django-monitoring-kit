from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.exceptions import APIException


class PrometheusUnavailableError(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Não foi possível consultar o Prometheus.'
    default_code = 'prometheus_unavailable'


class InvalidPrometheusClient(ImproperlyConfigured):
    def __init__(self, msg, *, alias=None):
        if alias is not None:
            msg = f'PROMETHEUS_CLIENTS[{alias!r}]: {msg}'

        super().__init__(msg)


class PrometheusClientDoesNotExist(InvalidPrometheusClient, KeyError):
    def __init__(self, *, alias):
        super().__init__(f"The Prometheus client '{alias}' is not configured.")
