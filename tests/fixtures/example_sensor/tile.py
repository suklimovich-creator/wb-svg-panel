"""После копирования подключить класс явно через tile(metadata.KIND)."""
import sys
from wbpanel.tiles_basic import Value


class ExampleSensor(Value):
    element = sys.modules[__package__]
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES
