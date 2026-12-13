"""Описание элемента today."""
from ..fields import CALENDARS, LIST

KIND = "today"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'calendars': CALENDARS, 'list': LIST}
SVG_TEMPLATE = "basic.tile_today"
ESP = {'type': 'today', 'skip_without_state': False}
