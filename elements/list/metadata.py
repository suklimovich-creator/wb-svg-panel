"""Описание элемента list."""
from ..fields import LIST

KIND = "list"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'list': LIST, 'font': ('Размер шрифта', 'positive')}
SVG_TEMPLATE = "basic.tile_list"
ESP = {'type': 'info', 'skip_without_state': False}

SERVICE_READS = ('get_list',)
SERVICE_ACTIONS = {'add_item': 'text', 'complete_item': 'item', 'reopen_item': 'item'}
