"""Описание элемента valve."""
from ..fields import LOOK, POWER

KIND = "valve"
ROLES = ('value', 'alarm')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**POWER, 'valve': ('Имя крана', 'text'), 'module': ('Модуль', 'text'),
              'water': ('Вода', 'choice', 'cold', 'hot'), 'look': LOOK, 'invert': ('Инверсия', 'boolean')}
SVG_TEMPLATE = "basic.tile_valve"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"open": ("value", "power"), "alarm": ("alarm", "power")}
ACTIONS = {"close_valve": ("value", "", "close")}
