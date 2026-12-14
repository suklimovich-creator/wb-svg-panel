"""Описание элемента leak."""
KIND = "leak"
ROLES = ('alarm', 'reset')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'sensors': ('Датчики протечки', 'json', '["bath"]'), 'channel': ('Канал датчика', 'channel')}
SVG_TEMPLATE = "basic.tile_leak"
ESP = {'type': 'leak', 'skip_without_state': False}

STATES = {"alarm": ("alarm", "power")}
ACTIONS = {}
