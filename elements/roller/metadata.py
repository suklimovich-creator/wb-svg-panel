"""Описание элемента roller."""
from ..fields import COVER

KIND = "roller"
ROLES = ('target', 'goal', 'state', 'stop')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = COVER
SVG_TEMPLATE = "devices.tile_roller"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"position": ("target", "position"), "motion": ("state", "number")}
ACTIONS = {"set_position": ("target", "percent", "position"),
           "move_cover": ("target", "direction", "cover")}
