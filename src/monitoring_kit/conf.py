from django.conf import settings

from .exceptions import InvalidMonitoringSettings, UnknownMonitoringSetting

DEFAULTS = {
    'DASHBOARD_FILE': None,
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


def user_settings():
    configured = getattr(settings, 'MONITORING_KIT', {})

    if not isinstance(configured, dict):
        raise InvalidMonitoringSettings(f'MONITORING_KIT must be a dict, not {type(configured).__name__}.')

    unknown = configured.keys() - DEFAULTS.keys()

    if unknown:
        raise UnknownMonitoringSetting(unknown, valid=DEFAULTS)

    interval = configured.get('SCRAPE_INTERVAL', DEFAULTS['SCRAPE_INTERVAL'])

    if type(interval) is not int or interval < 1:
        raise InvalidMonitoringSettings("MONITORING_KIT['SCRAPE_INTERVAL'] must be a positive number of seconds.")

    return configured


def get(name):
    return user_settings().get(name, DEFAULTS[name])
