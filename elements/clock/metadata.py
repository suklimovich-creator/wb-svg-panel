"""Описание элемента clock."""
from ..fields import AXES, GRID, WEATHER_FIELDS

KIND = "clock"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**{**AXES, 'grid': GRID}, **WEATHER_FIELDS,
    'view': ('Режим часов', 'choice', 'clock', 'weather', 'clock_weather'),
    'timer_picker': ('Установка таймера', 'choice', 'drums', 'dial', 'rings', 'tape')}
SVG_TEMPLATE = "forecast.tile_clock"
ESP = {'type': 'clock', 'skip_without_state': False}

from ..forecast.metadata import SERVICE_READS
