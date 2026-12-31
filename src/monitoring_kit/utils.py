import json
import math
from string import Template

from . import conf


def finite_float(raw: str) -> float | None:
    """
    Converte um valor do Prometheus em ``float``, ou em ``None`` se ele não for finito.

    O Prometheus envia os valores como texto, que pode ser ``NaN``, ``+Inf`` ou ``-Inf`` (uma divisão por zero quando
    não há tráfego, por exemplo). O JSON não representa nenhum deles, e a resposta falharia ao ser renderizada.
    """
    value = float(raw)

    if not math.isfinite(value):
        return None

    return value


def render_expression(expression: str, **values: str | int) -> str:
    """Substitui as variáveis de uma expressão do dashboard.

    O filtro de job vem sempre das configurações do projeto; sem um job definido, casa com qualquer um.

    Args:
        expression: Consulta PromQL com as variáveis a substituir.
        values: Valores das demais variáveis usadas pela consulta.
    """
    job = conf.get('PROMETHEUS_JOB')
    job_matcher = f'job={json.dumps(job)}' if job else 'job=~".*"'

    return Template(expression).substitute(job=job_matcher, **values)
