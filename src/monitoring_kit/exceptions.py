from collections.abc import Iterable

from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidMonitoringSettings(ImproperlyConfigured):
    """A configuração do kit no projeto não pode ser usada.

    Lançada quando a aplicação inicia e novamente no acesso, se a configuração mudar em tempo de execução.
    É um erro de configuração: corrija o módulo de settings em vez de capturá-la.
    """


class UnknownMonitoringSetting(InvalidMonitoringSettings):
    """A configuração tem chaves que o kit não lê, geralmente por erro de digitação.

    Ignorá-las aplicaria os padrões sem avisar: um filtro de job escrito errado, por exemplo,
    somaria as métricas de todas as aplicações coletadas pelo Prometheus.

    Attributes:
        keys: As chaves não reconhecidas, em ordem.
    """

    def __init__(self, keys: Iterable[object], *, valid: Iterable[str]) -> None:
        self.keys = tuple(sorted(map(str, keys)))
        unknown = ', '.join(map(repr, self.keys))
        expected = ', '.join(map(repr, sorted(valid)))

        super().__init__(f'MONITORING_KIT has unknown keys: {unknown}. Valid keys are: {expected}.')


class InvalidDashboard(InvalidMonitoringSettings):
    """O arquivo do dashboard não pode ser lido, não é um JSON válido ou não segue o formato esperado."""


class PrometheusUnavailableError(APIException):
    """O Prometheus não respondeu ou respondeu com erro.

    O DRF a transforma em uma resposta 503 com o código ``prometheus_unavailable``. A causa é
    registrada no log pelo cliente e não é enviada ao cliente.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Não foi possível consultar o Prometheus.'
    default_code = 'prometheus_unavailable'
