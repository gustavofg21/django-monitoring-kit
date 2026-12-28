from django.db import models


class Monitoring(models.Model):
    """Existe apenas para o Django criar a permissão de acesso; não tem tabela no banco."""

    class Meta:
        managed = False
        verbose_name = 'Monitoramento'
        verbose_name_plural = 'Monitoramento'

        default_permissions = ()
        permissions = [
            ('view_monitoring', 'Pode ver o monitoramento'),
        ]
