"""Описание элемента forecast."""
from ..fields import AXES, GRID, WEATHER_FIELDS

KIND = "forecast"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**{**AXES, 'grid': GRID, 'period': ('Период прогноза', 'choice', '12h', '12h', '24h', '3d', '7d')}, **WEATHER_FIELDS}
SVG_TEMPLATE = "forecast.tile_forecast"
ESP = {'type': 'weather', 'skip_without_state': False}

SERVICE_READS = ('get_forecast',)
