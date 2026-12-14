"""Описание элемента tv."""
from ..fields import DEVICE, LOOK

KIND = "tv"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'device': DEVICE, 'look': LOOK, 'apps': ('Приложения', 'json', '["app_rutube"]')}
SVG_TEMPLATE = "basic.tile_tv / basic.tile_switch"
ESP = {'type': 'tv', 'skip_without_state': False}

STATES = {"power": ("power", "power"), "online": ("online", "power")}
ACTIONS = {"set_power": ("power", "on", "boolean"), "press_key": ("key", "key", "key")}
