from django.conf import settings

DEFAULTS = {
    'PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
        'monitoring_kit.permissions.HasMonitoringPermission',
    ),
    'ACCESS_PERMISSION': 'monitoring_kit.view_monitoring',
    'JOB': None,
    'AUTH_VIEWS': ('admin:.*',),
}


def get(name):
    return getattr(settings, 'MONITORING_KIT', {}).get(name, DEFAULTS[name])
