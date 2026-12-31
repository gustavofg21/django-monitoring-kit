from typing import Any

from django.conf import settings

from .exceptions import InvalidMonitoringSettings, UnknownMonitoringSetting

DEFAULTS: dict[str, Any] = {
    'CACHE_TIMEOUT': 15,
    'DASHBOARD_FILE': None,
    'PROMETHEUS_HEADERS': {},
    'PROMETHEUS_JOB': None,
    'PROMETHEUS_URL': None,
    'PROMETHEUS_TIMEOUT': 15.0,
    'REQUIRED_PERMISSION': 'monitoring_kit.view_monitoring',
    'PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
        'monitoring_kit.permissions.HasMonitoringPermission',
    ),
    'AUTH_VIEWS': ('admin:.*',),
    'SCRAPE_INTERVAL': 15,
}


def user_settings() -> dict[str, Any]:
    """Retorna as configurações do projeto depois de validá-las.

    Raises:
        UnknownMonitoringSetting: Há chaves que o kit não lê.
        InvalidMonitoringSettings: Configuração inválida.
    """
    configured = getattr(settings, 'MONITORING_KIT', {})

    if not isinstance(configured, dict):
        raise InvalidMonitoringSettings(f'MONITORING_KIT must be a dict, not {type(configured).__name__}.')

    unknown = configured.keys() - DEFAULTS.keys()

    if unknown:
        raise UnknownMonitoringSetting(unknown, valid=DEFAULTS)

    interval = configured.get('SCRAPE_INTERVAL', DEFAULTS['SCRAPE_INTERVAL'])

    if type(interval) is not int or interval < 1:
        raise InvalidMonitoringSettings("MONITORING_KIT['SCRAPE_INTERVAL'] must be a positive number of seconds.")

    cache_timeout = configured.get('CACHE_TIMEOUT', DEFAULTS['CACHE_TIMEOUT'])

    if type(cache_timeout) is not int or cache_timeout < 0:
        raise InvalidMonitoringSettings("MONITORING_KIT['CACHE_TIMEOUT'] must be zero or a positive number of seconds.")

    headers = configured.get('PROMETHEUS_HEADERS', DEFAULTS['PROMETHEUS_HEADERS'])

    if not isinstance(headers, dict) or not all(isinstance(item, str) for pair in headers.items() for item in pair):
        raise InvalidMonitoringSettings("MONITORING_KIT['PROMETHEUS_HEADERS'] must be a dict of strings.")

    return configured


def get(name: str) -> Any:
    """Retorna uma opção configurada no projeto ou o seu padrão.

    A configuração é validada a cada chamada, então mudanças em tempo de execução também são verificadas.

    Args:
        name: Nome da opção.
    """
    return user_settings().get(name, DEFAULTS[name])
