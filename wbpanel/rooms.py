"""Schema 4. Resolve physical membership once, independently of rendered sections."""
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
import re
from typing import Optional, Tuple

from .editor_documents import DocumentError


@dataclass(frozen=True)
class Membership:
    room: Optional[str]
    candidates: Tuple[str, ...] = ()

    @property
    def issue(self):
        if not self.room:
            return "room_conflict" if len(self.candidates) > 1 else "missing_room"


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _check_rooms(rooms, elements):
    if not isinstance(rooms, dict):
        raise DocumentError("rooms должен быть словарём")
    fields = {"title", "aliases", "icon", "floor", "order", "sensors", "lights", "groups"}
    for key, spec in rooms.items():
        if not isinstance(key, str) or not re.fullmatch(r"[\w.-]{1,96}", key):
            raise DocumentError("Некорректный ID комнаты в rooms")
        if _text(spec):
            continue
        if not isinstance(spec, dict) or set(spec) - fields or not _text(spec.get("title")):
            raise DocumentError("Проверьте название и свойства комнаты в rooms")
        aliases = spec.get("aliases", [])
        if not isinstance(aliases, list) or not all(map(_text, aliases)):
            raise DocumentError("rooms.aliases должен быть списком имён")
        if ("icon" in spec and not _text(spec["icon"]) or
                "floor" in spec and type(spec["floor"]) is not int and not _text(spec["floor"]) or
                type(spec.get("order", 0)) is not int):
            raise DocumentError("Проверьте icon, floor и order в rooms")
        from .command_groups import validate
        validate(spec, elements)
        sensors, lights = spec.get("sensors", {}), spec.get("lights", [])
        if not isinstance(sensors, dict) or not all(map(_text, sensors)) or not isinstance(lights, list):
            raise DocumentError("rooms.sensors должен быть словарём, rooms.lights — списком")
        if any(not _text(ref) or ref not in elements for ref in [*sensors.values(), *lights]):
            raise DocumentError("В sensors или lights указана неизвестная ссылка на elements")
        if len(set(lights)) != len(lights):
            raise DocumentError("Повтор устройства в rooms.lights")


def memberships(doc, tile_lists):
    """Keys are original YAML paths. Never write an inherited value back into YAML."""
    data = doc.data
    rooms, elements, panels = data.get("rooms", {}), data.get("elements", {}), data["panels"]
    _check_rooms(rooms, elements)

    def room(obj, path):
        if "room" not in obj:
            return None
        value = obj["room"]
        loc = path + ("room",)
        for i in range(len(loc) + 1):
            node = doc.nodes.get(loc[:i])
            if node and (node.tag == "!secret" or
                         isinstance(node.value, str) and "${" in node.value):
                raise DocumentError("Для room нужен открытый ID комнаты")
        if value is not None and (not isinstance(value, str) or value not in rooms):
            raise DocumentError("Поле room должно ссылаться на rooms или содержать null")
        return value

    graph = TopologicalSorter()
    owners = {}
    for name, panel in panels.items():
        owners[name] = room(panel, ("panels", name))
        for section in panel.get("sections") or []:
            if not isinstance(section, dict) or "from" not in section:
                continue
            refs = section["from"]
            if isinstance(refs, str):
                refs = [refs]
            if not isinstance(refs, list) or any(not isinstance(r, str) or r not in panels for r in refs):
                raise DocumentError("В from нужна ссылка на существующую панель")
            graph.add(name, *refs)
    try:
        graph.prepare()
    except CycleError:
        raise DocumentError("Цикл ссылок from между панелями") from None

    result = {}
    inherited = {key: set() for key in elements}
    for path, _, tiles in tile_lists(panels, legacy=True):
        owner = owners[path[1]]
        for i, tile in enumerate(tiles):
            loc = path + (i,)
            if "element" in tile:
                if owner:
                    inherited[tile["element"]].add(owner)
            else:
                result[loc] = Membership(room(tile, loc) if "room" in tile else owner)
    for loc, key in doc.chip_elements.items():
        if owners[loc[1]]:
            inherited[key].add(owners[loc[1]])
    for key, item in elements.items():
        path = ("elements", key)
        choices = tuple(sorted(inherited[key]))
        if "room" in item:
            result[path] = Membership(room(item, path))
        else:
            result[path] = Membership(choices[0] if len(choices) == 1 else None, choices)
    return result
