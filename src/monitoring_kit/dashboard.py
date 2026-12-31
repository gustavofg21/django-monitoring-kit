import json
import math
from collections.abc import Mapping
from pathlib import Path
from string import Template
from typing import Any

from rest_framework import serializers

from . import conf
from .exceptions import InvalidDashboard

DEFAULT_PATH = Path(__file__).with_name('dashboard.json')


class StringField(serializers.CharField):
    """``CharField`` que recusa números em vez de convertê-los em texto."""

    def to_internal_value(self, data: Any) -> str:
        if not isinstance(data, str):
            self.fail('invalid')

        return super().to_internal_value(data)


class NumberField(serializers.FloatField):
    """``FloatField`` que recusa textos, booleanos e valores não finitos."""

    def to_internal_value(self, data: Any) -> float:
        if type(data) not in (int, float) or not math.isfinite(data):
            self.fail('invalid')

        return super().to_internal_value(data)


class StrictSerializer(serializers.Serializer):
    """Serializer que recusa campos não declarados, que o DRF descartaria sem avisar."""

    def to_internal_value(self, data: Any) -> Any:
        if isinstance(data, Mapping):
            unknown = data.keys() - self.fields.keys()

            if unknown:
                raise serializers.ValidationError({name: ['Unknown field.'] for name in sorted(unknown)})

        return super().to_internal_value(data)


class ExpressionSerializer(StrictSerializer):
    """Base das definições com uma consulta PromQL que aceita as variáveis de ``variables``."""

    variables: tuple[str, ...] = ()

    expression = StringField()

    def validate_expression(self, expression: str) -> str:
        try:
            Template(expression).substitute(dict.fromkeys(self.variables, ''))
        except KeyError as error:
            allowed = ', '.join(f'${name}' for name in self.variables)
            raise serializers.ValidationError(f'Uses ${error.args[0]}; only {allowed} are available.') from None
        except ValueError:
            raise serializers.ValidationError('Has a loose "$"; write "$$" for a literal one.') from None

        return expression


class SeriesDefinitionSerializer(ExpressionSerializer):
    """Consulta de um gráfico. A linha é nomeada por ``name`` ou pelo valor do rótulo ``label`` da métrica."""

    variables = ('job', 'window')

    name = StringField(allow_blank=True, default='')
    label = StringField(required=False)  # pyright: ignore[reportAssignmentType]


class StatDefinitionSerializer(ExpressionSerializer):
    """Indicador de valor único. A sua consulta não recebe a janela de tempo do período.

    Os limiares são opcionais e vêm em par, pois é a ordem entre eles que diz se o valor piora ao subir ou ao cair.
    """

    variables = ('job',)

    key = StringField()
    label = StringField()  # pyright: ignore[reportAssignmentType]
    unit = StringField(allow_blank=True)
    warning = NumberField(required=False)
    critical = NumberField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if ('warning' in attrs) != ('critical' in attrs):
            raise serializers.ValidationError('Set both "warning" and "critical", or neither.')

        if 'warning' in attrs and attrs['warning'] == attrs['critical']:
            raise serializers.ValidationError('"warning" and "critical" must differ.')

        return attrs


class PanelDefinitionSerializer(StrictSerializer):
    """Gráfico do dashboard, que precisa de ao menos uma série."""

    key = StringField()
    title = StringField()
    description = StringField(allow_blank=True)
    unit = StringField(allow_blank=True)
    series = SeriesDefinitionSerializer(many=True, allow_empty=False)


class TableDefinitionSerializer(ExpressionSerializer):
    """Ranking de ``tables``. ``name`` é o rótulo da métrica que identifica cada linha."""

    variables = ('job', 'window', 'auth_views', 'limit')

    key = StringField()
    title = StringField()
    description = StringField(allow_blank=True)
    unit = StringField(allow_blank=True)
    name = StringField()
    name_label = StringField()
    value_label = StringField()


class DashboardSerializer(StrictSerializer):
    """Documento completo do dashboard. As seções são opcionais, e as chaves não se repetem dentro de uma seção."""

    panels = PanelDefinitionSerializer(many=True, default=list)
    stats = StatDefinitionSerializer(many=True, default=list)
    tables = TableDefinitionSerializer(many=True, default=list)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        for section, items in attrs.items():
            if len(items) != len({item['key'] for item in items}):
                raise serializers.ValidationError({section: ['Every "key" must be unique.']})

        return attrs


def load() -> dict[str, Any]:
    """Retorna o dashboard configurado no projeto ou o que acompanha o kit, já validado.

    Raises:
        InvalidDashboard: O arquivo não pode ser lido, não é um JSON válido ou não segue o formato esperado.
    """
    path = str(conf.get('DASHBOARD_FILE') or DEFAULT_PATH)
    prefix = f'MONITORING_KIT dashboard {path!r}'

    try:
        document = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise InvalidDashboard(f'{prefix}: {error}') from error

    serializer = DashboardSerializer(data=document)

    if not serializer.is_valid():
        raise InvalidDashboard(f'{prefix}: {json.dumps(serializer.errors, ensure_ascii=False)}')

    return serializer.validated_data
