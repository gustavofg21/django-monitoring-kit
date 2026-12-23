import math


def finite_float(raw):
    """
    Converte um valor do Prometheus em ``float``, ou em ``None`` se ele não for finito.

    O Prometheus envia os valores como texto, que pode ser ``NaN``, ``+Inf`` ou ``-Inf`` (uma divisão por zero quando
    não há tráfego, por exemplo). O JSON não representa nenhum deles, e a resposta falharia ao ser renderizada.
    """
    value = float(raw)

    if not math.isfinite(value):
        return None

    return value
