"""Описание элемента dimmer."""
from ..fields import LOOK, POWER

KIND = "dimmer"
ROLES = ('switch', 'bright')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**POWER, 'look': LOOK}
SVG_TEMPLATE = "devices.tile_dimmer"
ESP = {'type': 'dimmer', 'skip_without_state': True}
