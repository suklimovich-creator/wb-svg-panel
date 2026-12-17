"""Описание элемента today."""
from ..fields import CALENDARS, LIST

KIND = "today"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'calendars': CALENDARS, 'list': LIST}
SVG_TEMPLATE = "basic.tile_today"
ESP = {'type': 'today', 'skip_without_state': False}

SERVICE_READS = ('get_agenda', 'get_list')
SERVICE_ACTIONS = {'add_item': 'text', 'complete_item': 'item', 'reopen_item': 'item'}
