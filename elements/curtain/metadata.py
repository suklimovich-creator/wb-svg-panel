"""Описание элемента curtain."""
from ..fields import COVER

KIND = "curtain"
ROLES = ('target', 'left', 'right', 'state', 'stop')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = COVER
SVG_TEMPLATE = "devices.tile_curtain"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"position": ("target", "position"), "motion": ("state", "number")}
ACTIONS = {"set_position": ("target", "percent", "position"),
           "move_cover": ("target", "direction", "cover")}
