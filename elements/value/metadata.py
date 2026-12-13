"""Описание элемента value."""
KIND = "value"
ROLES = ('value',)
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'channel': ('Канал показания', 'channel'),
 'unit': ('Единица измерения', 'text'),
 'digits': ('Знаков после запятой', 'integer', 0, 10)}
SVG_TEMPLATE = "basic.tile_value"
ESP = {'type': 'sensor', 'skip_without_state': True}

STATES = {"value": ("value", "number")}
ACTIONS = {}
