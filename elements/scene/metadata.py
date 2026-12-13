"""Описание элемента scene."""
KIND = "scene"
ROLES = ('value',)
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'command_on': ('Команда запуска', 'text')}
SVG_TEMPLATE = "basic.tile_scene"
ESP = {'type': 'scene', 'skip_without_state': True}

STATES = {}
ACTIONS = {"run_scene": ("value", None, "trigger")}
