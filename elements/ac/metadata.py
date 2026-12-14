"""Описание элемента ac."""
from ..fields import DEVICE, LOOK, TEMPERATURE, VIEW

KIND = "ac"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**TEMPERATURE, 'device': DEVICE, 'step': ('Шаг уставки', 'positive'),
           'look': LOOK, 'view': VIEW, 'room': ('Комната', 'text')}
SVG_TEMPLATE = "ac.tile_ac"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"power": ("power", "power"), "current": ("current_temp", "temperature"),
          "target": ("target_temp", "temperature"), "mode": ("mode", "option"),
          "fan": ("fan_mode", "option")}
ACTIONS = {"set_power": ("power", "on", "boolean"),
           "set_target": ("target_temp", "temperature", "temperature"),
           "set_mode": ("mode", "mode", "option"), "set_fan": ("fan_mode", "fan", "option")}
