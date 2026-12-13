"""Описание элемента ac."""
from ..fields import DEVICE, LOOK, TEMPERATURE, VIEW

KIND = "ac"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**TEMPERATURE, 'device': DEVICE, 'step': ('Шаг уставки', 'positive'),
           'look': LOOK, 'view': VIEW, 'room': ('Комната', 'text')}
SVG_TEMPLATE = "ac.tile_ac"
ESP = {'type': 'info', 'skip_without_state': False}
