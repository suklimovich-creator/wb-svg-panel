"""Описание элемента thermostat."""
from ..fields import LOOK, SCALE

KIND = "thermostat"
ROLES = ('current', 'target', 'state', 'mode')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**SCALE, 'look': LOOK, 'target_min': ('Минимальная уставка', 'number'),
                   'target_max': ('Максимальная уставка', 'number'), 'digits': ('Знаков после запятой', 'integer', 0, 10),
                   'command_mode_on': ('Команда включения режима', 'text'),
                   'command_mode_off': ('Команда выключения режима', 'text')}
SVG_TEMPLATE = "devices.tile_thermostat"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"mode": ("mode", "number"), "current": ("current", "temperature"),
          "target": ("target", "temperature"), "working": ("state", "number")}
ACTIONS = {"set_target": ("target", "temperature", "temperature")}
