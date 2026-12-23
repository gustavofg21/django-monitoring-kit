import json
from dataclasses import MISSING, dataclass, fields
from pathlib import Path
from string import Template

from . import conf
from .exceptions import InvalidDashboard

DEFAULT_PATH = Path(__file__).with_name('dashboard.json')


@dataclass(frozen=True)
class Series:
    expression: str
    name: str = ''
    label: str | None = None


@dataclass(frozen=True)
class Panel:
    key: str
    title: str
    description: str
    unit: str
    series: tuple[Series, ...]


@dataclass(frozen=True)
class Stat:
    key: str
    label: str
    unit: str
    expression: str


@dataclass(frozen=True)
class Table:
    key: str
    title: str
    description: str
    unit: str
    name: str
    name_label: str
    value_label: str
    expression: str


@dataclass(frozen=True)
class Dashboard:
    panels: tuple[Panel, ...]
    stats: tuple[Stat, ...]
    tables: tuple[Table, ...]


SECTIONS = {
    'panels': (Panel, ('job', 'window')),
    'stats': (Stat, ('job',)),
    'tables': (Table, ('job', 'window', 'auth_views')),
}


def load():
    """Retorna o dashboard de ``MONITORING_KIT['DASHBOARD']`` ou o que acompanha o kit."""
    path = str(conf.get('DASHBOARD') or DEFAULT_PATH)

    try:
        document = json.loads(Path(path).read_text(encoding='utf-8'))

        if not isinstance(document, dict):
            raise ValueError('the file must contain an object.')

        unknown = document.keys() - SECTIONS.keys()

        if unknown:
            raise ValueError(f'unknown sections: {", ".join(sorted(unknown))}.')

        sections = {}

        for section, (item_class, variables) in SECTIONS.items():
            entries = document.get(section, [])

            if not isinstance(entries, list):
                raise ValueError(f'{section} must be a list.')

            items = tuple(
                _item(entry, item_class, f'{section}[{index}]', variables) for index, entry in enumerate(entries)
            )

            if len(items) != len({item.key for item in items}):
                raise ValueError(f'{section}: every "key" must be unique.')

            sections[section] = items
    except (OSError, ValueError) as error:
        raise InvalidDashboard(f'MONITORING_KIT dashboard {path!r}: {error}') from error

    return Dashboard(**sections)


def _item(entry, item_class, where, variables):
    if not isinstance(entry, dict):
        raise ValueError(f'{where} must be an object.')

    known = {field.name for field in fields(item_class)}
    required = {field.name for field in fields(item_class) if field.default is MISSING}
    unknown = entry.keys() - known
    missing = required - entry.keys()

    if unknown:
        raise ValueError(f'{where} has unknown fields: {", ".join(sorted(unknown))}.')

    if missing:
        raise ValueError(f'{where} is missing fields: {", ".join(sorted(missing))}.')

    values = dict(entry)

    for name, value in values.items():
        if name == 'series':
            if not isinstance(value, list) or not value:
                raise ValueError(f'{where}.series must be a non-empty list.')

            values[name] = tuple(
                _item(item, Series, f'{where}.series[{index}]', variables) for index, item in enumerate(value)
            )
        elif not isinstance(value, str):
            raise ValueError(f'{where}.{name} must be a string.')

    if 'expression' in values:
        try:
            Template(values['expression']).substitute(dict.fromkeys(variables, ''))
        except KeyError as error:
            allowed = ', '.join(f'${name}' for name in variables)
            raise ValueError(f'{where}.expression uses ${error.args[0]}; only {allowed} are available.') from None
        except ValueError:
            raise ValueError(f'{where}.expression has a loose "$"; write "$$" for a literal one.') from None

    return item_class(**values)
