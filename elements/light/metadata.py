"""Описание элемента light."""
from ..fields import LOOK, POWER, TEMPERATURE

KIND = "light"
ROLES = ('switch', 'bright', 'temp')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**POWER, **TEMPERATURE, 'look': LOOK, 'temp_unit': ('Шкала температуры', 'choice', 'percent', 'kelvin'),
              'cold_color': ('Холодный цвет', 'text'), 'warm_color': ('Тёплый цвет', 'text')}
SVG_TEMPLATE = "devices.tile_light"
ESP = {'type': 'dimmer', 'skip_without_state': True}

from ..dimmer.metadata import STATES as DIMMER_STATES, ACTIONS as DIMMER_ACTIONS

STATES = {**DIMMER_STATES, "color_temperature": ("temp", "kelvin")}
ACTIONS = {**DIMMER_ACTIONS, "set_color_temperature": ("temp", "kelvin", "kelvin")}
