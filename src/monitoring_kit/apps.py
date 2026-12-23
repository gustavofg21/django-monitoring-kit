from django.apps import AppConfig

from . import conf


class MonitoringKitConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitoring_kit'
    verbose_name = 'Monitoramento'

    def ready(self):
        conf.user_settings()
