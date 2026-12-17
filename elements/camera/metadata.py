"""Описание элемента camera."""
KIND = "camera"
ROLES = ()
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {'camera': ('Имя камеры', 'text'), 'name': ('Запасное имя камеры', 'text')}
SVG_TEMPLATE = "basic.tile_camera"
ESP = {'type': 'camera', 'skip_without_state': False}

SERVICE_READS = ('get_snapshot',)
