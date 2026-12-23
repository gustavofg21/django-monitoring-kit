from django.conf import settings

from .exceptions import InvalidMonitoringSettings, UnknownMonitoringSetting

DEFAULTS = {
    'PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
        'monitoring_kit.permissions.HasMonitoringPermission',
    ),
    'ACCESS_PERMISSION': 'monitoring_kit.view_monitoring',
    'JOB': None,
    'AUTH_VIEWS': ('admin:.*',),
    'DASHBOARD': None,
}


def user_settings():
    configured = getattr(settings, 'MONITORING_KIT', {})

    if not isinstance(configured, dict):
        raise InvalidMonitoringSettings(f'MONITORING_KIT must be a dict, not {type(configured).__name__}.')

    unknown = configured.keys() - DEFAULTS.keys()

    if unknown:
        raise UnknownMonitoringSetting(unknown, valid=DEFAULTS)

    return configured


def get(name):
    return user_settings().get(name, DEFAULTS[name])
