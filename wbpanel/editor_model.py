"""Resolve managed panel tiles without changing the runtime tile contract."""

from copy import deepcopy
from dataclasses import replace

import re

from .editor_documents import DocumentError, MANAGED_SCHEMAS, INLINE_SCHEMAS
from .registry import REGISTRY, resolve_type

CUSTOM_TILE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
NUMBERED_TILE_ID = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)-([0-9]{1,18})")


def _part(value):
    # Keep path separators and dots out of individual components.
    return re.sub(r"[^a-zA-Z0-9-]", lambda m: "_%x_" % ord(m[0]), str(value))


def _address(panel, section, ref, kind="tiles"):
    scope = "main" if section is None else (
        "section-%d" % (section + 1) if isinstance(section, int) else "key-" + _part(section))
    return ".".join(("tile" if kind == "tiles" else "chip", _part(panel), scope, _part(ref)))


def placement_id(panel, item, section=None):
    if "id" in item or not isinstance(item.get("element"), str):
        return item.get("id")
    return _address(panel, section, item["element"])


def legacy_placements(data):
    """Only former automatic placement IDs, never inline tiles or device IDs."""
    from .references import containers
    if data.get("schema") != 4:
        return
    for path, block in containers(data["panels"]):
        for kind in ("tiles", "chips"):
            for i, item in enumerate(block.get(kind) or []):
                if (item.get("element") or kind == "chips" and (item.get("ref") or item.get("system"))) and (
                        re.fullmatch(r"ref-[0-9a-f]{64}(?:-\d+)?", item.get("id", ""))):
                    yield path + (kind, i), item


def next_tile_id(tile, occupied):
    kind = resolve_type(tile, None)
    if not CUSTOM_TILE_ID.fullmatch(kind):
        kind = "tile"
    prefix = kind + "-"
    numbers = (int(value[len(prefix):]) for value in occupied
               if value.startswith(prefix) and re.fullmatch(r"[0-9]{1,18}", value[len(prefix):]))
    return "%s%03d" % (prefix, max(numbers, default=0) + 1)


def reserve_tile_id(counters, stable_id):
    match = NUMBERED_TILE_ID.fullmatch(stable_id)
    if match:
        kind, number = match.groups()
        previous = counters.get(kind)
        if previous is None or int(number) > int(previous.rsplit("-", 1)[1]):
            counters[kind] = stable_id
            return True
    return False


PLACEMENT = frozenset(("w", "h", "title"))


def _mapping(value, what):
    if not isinstance(value, dict):
        raise DocumentError("%s: ожидался словарь" % what)
    return value


def _sequence(value, what):
    if not isinstance(value, list):
        raise DocumentError("%s: ожидался список" % what)
    return value


def tile_lists(panels, legacy=False):
    for name, panel in panels.items():
        _mapping(panel, "Панель")
        base = ("panels", name)
        if "tiles" in panel and (not legacy or panel["tiles"] is not None):
            yield base + ("tiles",), panel, _sequence(panel["tiles"], "tiles")
        sections = panel.get("sections", [])
        if legacy and sections is None:
            continue
        for index, section in enumerate(_sequence(sections, "sections")):
            if not isinstance(section, dict):
                if legacy or isinstance(section, str):
                    continue
                raise DocumentError("Ожидалось описание раздела")
            if "tiles" in section and (not legacy or section["tiles"] is not None):
                yield base + ("sections", index, "tiles"), section, _sequence(section["tiles"], "tiles")


def addresses(data):
    """Stable names for schema 4. A section key survives moving or renaming a tab."""
    result, explicit, seen = {}, set(), {}
    from .references import containers
    reserved = {obj["id"] for _, part in containers(data["panels"])
                for kind in ("chips", "tiles") for obj in part.get(kind) or []
                if isinstance(obj, dict) and isinstance(obj.get("id"), str)}
    for name, panel in data["panels"].items():
        for index, part in enumerate([panel] + (panel.get("sections") or [])):
            if not isinstance(part, dict):
                continue
            path = ("panels", name)
            section = None
            if index:
                path += ("sections", index - 1)
                section = part.get("key")
                if section is not None:
                    if not isinstance(section, str) or not section.strip() or (name, section) in explicit:
                        raise DocumentError("Нужен уникальный key раздела")
                    explicit.add((name, section))
                else:
                    section = index - 1
            for kind in ("tiles", "chips"):
                for i, item in enumerate(part.get(kind) or []):
                    if not isinstance(item, dict):
                        raise DocumentError("Нужно описание размещения")
                    if "template" in item and not isinstance(item["template"], str):
                        raise DocumentError("Укажите строковый ID шаблона")
                    value = item.get("id")
                    if "id" not in item:
                        ref = item.get("element") or item.get("ref") or item.get("system")
                        if not ref:
                            raise DocumentError("Встроенной плитке нужен id")
                        base = _address(name, section, ref, kind)
                        if kind == "chips" and item.get("property"):
                            base += "." + _part(item["property"])
                        # Old layouts may contain repeated tiles. Keep both editable.
                        n = seen.get(base, 0)
                        while True:
                            n += 1
                            value = base if n == 1 else "%s-%d" % (base, n)
                            if value not in reserved:
                                break
                        seen[base] = n
                        reserved.add(value)
                    if not isinstance(value, str) or not value.strip():
                        raise DocumentError("Некорректный id размещения")
                    result[path + (kind, i)] = value
    if len(set(result.values())) != len(result):
        raise DocumentError("Повторяющийся id размещения")
    return result


def address(doc, name, section, index, item):
    if doc.data.get("schema") != 4:
        return placement_id(name, item, section)
    path = ("panels", name) + (() if section is None else ("sections", section))
    return doc.placement_ids[path + ("tiles", index)]


def resolve(documents):
    data = documents.data or {}
    _mapping(data, "Конфигурация")
    if "schema" not in data:
        return data, {}
    if type(data["schema"]) is not int or data["schema"] not in MANAGED_SCHEMAS:
        raise DocumentError("Неподдерживаемая версия schema")
    inline = data["schema"] in INLINE_SCHEMAS
    if inline:
        counters = _mapping(data.get("last_tile_ids", {}), "last_tile_ids")
        for kind, stable_id in counters.items():
            match = NUMBERED_TILE_ID.fullmatch(stable_id) if isinstance(stable_id, str) else None
            if not match or match.group(1) != kind:
                raise DocumentError("Некорректный счётчик ID плиток")
    elements = _mapping(data.get("elements", {} if inline else None), "elements")
    panels = _mapping(data.get("panels"), "panels")
    origins = {}
    for name, element in elements.items():
        _mapping(element, "Элемент")
        kind = element.get("type")
        if (not isinstance(name, str) or not name.strip()
                or "id" in element or "element" in element
                or (kind is not None and (not isinstance(kind, str) or kind not in REGISTRY))):
            raise DocumentError("Некорректное описание элемента библиотеки")
        origins[("element", name)] = replace(documents.origins[("elements", name)],
                                              stable_id=name)

    result = deepcopy(panels)
    local = PLACEMENT
    if data["schema"] == 4:
        from .references import compile_library
        local = PLACEMENT | {"template", "icon"}
        elements = compile_library(documents, elements, result, tile_lists)
        documents.placement_ids = addresses(data)
        for path, uid in documents.placement_ids.items():
            if path[-2] == "chips":
                origins["chip", uid] = replace(documents.origins[path], stable_id=uid)
    for path, container, instances in tile_lists(result, legacy=True):
        resolved = []
        for index, item in enumerate(instances):
            _mapping(item, "Экземпляр")
            if (not inline or "element" in item) and item.keys() - local - {"id", "element"}:
                raise DocumentError("Экземпляр содержит запрещённое переопределение")
            stable_id, ref = address(documents, path[1], path[3] if len(path) == 5 else None, index, item), item.get("element")
            if not isinstance(stable_id, str) or not stable_id.strip():
                raise DocumentError("Экземпляру нужен стабильный id")
            key = ("tile", stable_id)
            if key in origins:
                raise DocumentError("Повторяющийся id экземпляра")
            if (not inline or "element" in item) and (not isinstance(ref, str) or ref not in elements):
                raise DocumentError("Ссылка element не указывает на элемент библиотеки")
            origins[key] = replace(documents.origins[path + (index,)], stable_id=stable_id)
            if inline and "element" not in item:
                tile = {field: value for field, value in item.items() if field != "id"}
            else:
                tile = deepcopy(elements[ref])
                tile.update({field: item[field] for field in local if field in item})
            resolved.append(tile)
        container["tiles"] = resolved
    if data["schema"] == 4:
        from .profiles import validate
        validate(data)
        from .rooms import memberships
        documents.room_bindings = memberships(documents, tile_lists)
        return dict(data, panels=result, elements=elements), origins
    return dict(data, panels=result), origins
