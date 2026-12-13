"""Описание элемента roller."""
from ..fields import COVER

KIND = "roller"
ROLES = ('target', 'goal', 'state', 'stop')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = COVER
SVG_TEMPLATE = "devices.tile_roller"
ESP = {'type': 'info', 'skip_without_state': False}
