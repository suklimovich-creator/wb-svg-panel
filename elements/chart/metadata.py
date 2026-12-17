"""Описание элемента chart."""
from ..fields import AXES

KIND = "chart"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**AXES, 'series': ('Ряды графика', 'json', '[{"channel":"dev/temperature","unit":"°C"}]'),
              'points': ('Количество точек', 'integer', 2, 10000), 'range': ('Период графика', 'duration'),
              'info': ('Легенда', 'boolean'), 'show_span': ('Показывать период', 'boolean')}
SVG_TEMPLATE = "chart.tile_chart"
ESP = {'type': 'chart', 'skip_without_state': False}

STATES = {}
SERIES_STATE = "series_%d"
ACTIONS = {}
