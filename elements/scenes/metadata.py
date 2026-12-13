"""Описание элемента scenes."""
KIND = "scenes"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'items': ('Кнопки сцен', 'json', '[{"channel":"dev/scene","title":"Вечер"}]')}
SVG_TEMPLATE = "basic.tile_scenes"
ESP = {'type': 'scenes', 'skip_without_state': True}

STATES = {}
ACTIONS = {"run_scene": ("items", "scene", "choice")}
