"""Описание элемента agenda."""
from ..fields import CALENDARS

KIND = "agenda"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'calendars': CALENDARS}
SVG_TEMPLATE = "basic.tile_agenda"
ESP = {'type': 'today', 'skip_without_state': False}

SERVICE_READS = ('get_agenda',)
