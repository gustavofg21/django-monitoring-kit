from django.apps import AppConfig

from . import dashboard


class MonitoringKitConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitoring_kit'
    verbose_name = 'Monitoramento'

    def ready(self) -> None:
        """Carrega o dashboard para que um erro de configuração impeça a inicialização, em vez de só a requisição."""
        dashboard.load()
