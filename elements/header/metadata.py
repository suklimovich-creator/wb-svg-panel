"""Описание элемента header."""
KIND = "header"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'plain': ('Заголовок без фона', 'boolean'),
               'status': ('Чипы состояния', 'json', '[{"channel":"dev/status"}]')}
SVG_TEMPLATE = "basic.tile_header"
ESP = {'type': None, 'skip_without_state': True}

PRESENTATION_ONLY = True
