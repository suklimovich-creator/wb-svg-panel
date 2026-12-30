"""Schema 4 read projections. Only explicit refs become dependencies."""
import math
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from .editor_documents import ReferenceErrorYAML
from .registry import REGISTRY


@dataclass(frozen=True)
class Property:
    channel: str
    kind: str
    unit: str
    history: bool


UNITS = {"temperature": "°C", "position": "%", "percent": "%", "kelvin": "K"}
CHIP_FIELDS = {"element", "property", "ref", "id", "icon", "title", "digits", "unit",
               "when", "above", "below", "attention", "alarm", "badge", "badge_color",
               "chart", "template"}


def protected(doc, path):
    for i in range(len(path) + 1):
        node = doc.nodes.get(path[:i])
        if node and (node.tag == "!secret" or
                     isinstance(node.value, str) and "${" in node.value):
            return True
    return False


def split_ref(doc, path, value):
    if not isinstance(value, str) or protected(doc, path):
        raise ReferenceErrorYAML("Для ref нужна открытая ссылка элемент.свойство")
    key, _, prop = value.rpartition(".")
    if not key or not prop or key not in doc.data.get("elements", {}):
        raise ReferenceErrorYAML("Неизвестный источник ref. Ожидается элемент.свойство")
    return key, prop


def properties(doc, key, tile):
    """Expose only backed, read-only projections of declared state roles."""
    cls = REGISTRY.get(tile.get("type"))
    if not cls or tile.get("service"):
        return {}
    if tile.get("type") == "forecast":
        if protected(doc, ("elements", key, "device")):
            return {}
        device = tile.get("device", "weather")
        if not isinstance(device, str) or not device or "/" in device:
            return {}
        return {"temperature": Property(device + "/temperature", "temperature", "°C", True),
                "humidity": Property(device + "/humidity", "percent", "%", True)}
    obj = cls()
    roles = {role.name: obj.field_of(role) for role in obj.schema()}
    result = {}
    base = ("elements", key)
    for name, (role, kind) in getattr(cls.element.metadata, "STATES", {}).items():
        if kind not in ("number", "power", *UNITS):
            continue
        field = roles.get(role)
        if tile.get("type") == "ac":
            field = "device"
            channel = str(tile[field]) + "/" + role if tile.get(field) else None
        else:
            channel = tile.get(field)
        if (not isinstance(channel, str) or "/" not in channel or
                protected(doc, base + (field,)) or protected(doc, base + ("unit",))):
            continue
        # A channel is not a normalized reading when the device uses a custom scale.
        if (kind == "position" and tile.get("inverted") or
                kind == "power" and tile.get("invert") or
                kind == "kelvin" and tile.get("temp_unit") == "percent" or
                kind == "percent" and (tile.get("bright_max", 100) != 100 or tile.get("bright_min", 0))):
            continue
        unit = UNITS.get(kind, tile.get("unit", "") if tile.get("type") == "value" else "")
        if isinstance(unit, str):
            result[name] = Property(channel, kind, unit, kind != "power" and channel.count("/") == 1)
    return result


def template_contract(doc, key, actions=None):
    """Describe local template inputs without exposing bindings or granting access."""
    item = doc.data["elements"][key]
    values = {"self." + name: dict(kind=val.kind, unit=val.unit)
              for name, val in doc.properties[key].items()}
    if item.get("type") == "chart":
        values["self.series"] = dict(kind="series[]")
    if item.get("type") == "forecast":
        values["self.hourly_temperature"] = dict(kind="series", unit="°C")
        values["self.precipitation"] = dict(kind="series", unit="mm")
    # Only the caller with a live capability may supply validated action schemas.
    return dict(values=values, actions=actions or {})


def inputs(tile, path):
    kind = tile.get("type")
    if "ref" in tile:
        if kind != "value":
            raise ReferenceErrorYAML("Поле ref на плитке разрешено только для value")
        yield tile, path + ("ref",), "channel", tile["ref"]
    if "current_ref" in tile:
        if kind not in ("thermostat", "fancoil"):
            raise ReferenceErrorYAML("current_ref требует измерительного входа")
        yield tile, path + ("current_ref",), "channel_current", tile["current_ref"]
    if kind == "chart":
        if not isinstance(tile.get("series", []), list):
            raise ReferenceErrorYAML("series должен быть списком")
        for i, series in enumerate(tile.get("series") or []):
            if isinstance(series, dict) and "ref" in series:
                yield series, path + ("series", i, "ref"), "channel", series["ref"]


def compile_library(doc, elements, panels, tile_lists):
    """Build a derived copy. Raw editor documents and placement order stay intact."""
    library = deepcopy(elements)
    graph = TopologicalSorter()
    doc.properties = {}
    doc.consumers = defaultdict(set)
    doc.history_refs = set()
    doc.chip_elements = {}
    for key, tile in library.items():
        graph.add(key)
        for _, path, _, ref in inputs(tile, ("elements", key)):
            source, _ = split_ref(doc, path, ref)
            graph.add(key, source)
            doc.consumers[source].add(key)

    def lookup(source, prop, unit):
        value = doc.properties.get(source, {}).get(prop)
        if not value:
            raise ReferenceErrorYAML("Показатель ref недоступен или требует преобразования")
        if unit is not None and unit != value.unit:
            raise ReferenceErrorYAML("Несовместимые единицы измерения ref")
        return value

    def compile_tile(tile, base):
        if "template" in tile and not isinstance(tile["template"], str):
            raise ReferenceErrorYAML("Укажите строковый ID шаблона")
        for dest, path, field, ref in inputs(tile, base):
            if field in dest or tile.get("service"):
                raise ReferenceErrorYAML("Для одного входа выберите либо канал, либо ref")
            temp = field == "channel_current"
            value = lookup(*split_ref(doc, path, ref), "°C" if temp else dest.get("unit"))
            if value.kind == "power":
                raise ReferenceErrorYAML("Для числового входа нужен числовой показатель")
            if tile["type"] == "chart":
                if not value.history:
                    raise ReferenceErrorYAML("Для ряда ref требуется канал с историей WB")
                doc.history_refs.add(value.channel)
            if tile["type"] == "value":
                if "command_topic" in tile:
                    raise ReferenceErrorYAML("Показатель ref доступен только для чтения")
                tile["_read_projection"] = True
            if temp and value.channel.count("/") != 1 and not tile.get("source"):
                raise ReferenceErrorYAML("Явно задайте source для смешанных каналов")
            dest[field] = value.channel
            if value.unit and not temp:
                dest["unit"] = value.unit

    try:
        for key in graph.static_order():
            compile_tile(library[key], ("elements", key))
            doc.properties[key] = properties(doc, key, library[key])
    except CycleError:
        raise ReferenceErrorYAML("Цикл ссылок ref между элементами") from None

    for path, _, tiles in tile_lists(panels, legacy=True):
        for i, tile in enumerate(tiles):
            if isinstance(tile, dict) and "element" not in tile:
                compile_tile(tile, path + (i,))

    for path, container in containers(panels):
        chips = container.get("chips", [])
        if not isinstance(chips, list):
            raise ReferenceErrorYAML("chips должен быть списком")
        if chips and not isinstance(container.get("status", []), list):
            raise ReferenceErrorYAML("Для совместного использования chips и status нужны списки")
        for i, chip in enumerate(chips):
            loc = path + ("chips", i)
            if isinstance(chip, dict) and "system" in chip:
                if chip["system"] != "mqtt" or chip.keys() - {"system", "icon", "title", "id"}:
                    raise ReferenceErrorYAML("Системный чип поддерживает только mqtt")
                container.setdefault("status", []).append(dict(chip, _mqtt_status=True))
                continue
            if (not isinstance(chip, dict) or chip.keys() - CHIP_FIELDS or
                    ("element" in chip) == ("ref" in chip)):
                raise ReferenceErrorYAML("Чипу нужен один источник element или ref")
            if any(type(chip[k]) not in (int, float) or not math.isfinite(chip[k])
                   for k in ("above", "below") if k in chip):
                raise ReferenceErrorYAML("Порог чипа должен быть числом")
            if any(type(chip[k]) is not bool for k in ("alarm", "attention", "chart") if k in chip):
                raise ReferenceErrorYAML("Для alarm, attention и chart нужны true или false")
            if "ref" in chip:
                if "property" in chip:
                    raise ReferenceErrorYAML("Свойство уже задано в ref")
                source, prop = split_ref(doc, loc + ("ref",), chip["ref"])
            else:
                source = chip["element"]
                if not isinstance(source, str) or source not in library or protected(doc, loc + ("element",)):
                    raise ReferenceErrorYAML("Неизвестный элемент чипа")
                choices = doc.properties[source]
                default = next((k for k in ("value", "power", "current", "position") if k in choices), None)
                prop = chip.get("property", default)
                doc.chip_elements[loc] = source
            if not isinstance(prop, str):
                raise ReferenceErrorYAML("Чипу нужен публичный показатель")
            value = lookup(source, prop, chip.get("unit"))
            entry = {k: v for k, v in chip.items() if k in
                     ("icon", "title", "when", "above", "below", "attention", "alarm",
                      "badge", "badge_color", "chart")}
            entry["channel"] = value.channel
            if value.kind != "power":
                digits = chip.get("digits", library[source].get("digits", 1))
                if type(digits) is not int or not 0 <= digits <= 10:
                    raise ReferenceErrorYAML("Укажите digits от 0 до 10")
                entry.update(value_channel=value.channel, value_unit=value.unit, value_digits=digits,
                             _projection=True,
                             _reading=not any(k in chip for k in ("when", "above", "below")))
            if chip.get("chart"):
                if not value.history:
                    raise ReferenceErrorYAML("Для графика чипа нужен канал с историей")
                doc.history_refs.add(value.channel)
            container.setdefault("status", []).append(entry)
    return library


def containers(panels):
    for name, panel in panels.items():
        yield ("panels", name), panel
        for i, section in enumerate(panel.get("sections") or []):
            if isinstance(section, dict):
                yield ("panels", name, "sections", i), section


def dependencies(data, key):
    """Include indirect references and chip-only consumers in editor usage."""
    def reads(obj):
        for _, _, _, ref in inputs(obj, ()):
            if isinstance(ref, str):
                yield ref.rpartition(".")[0]
    users, panels = {key}, set()
    reverse = defaultdict(set)
    for name, tile in data.get("elements", {}).items():
        for ref in reads(tile):
            reverse[ref].add(name)
    todo = [key]
    while todo:
        for name in reverse[todo.pop()] - users:
            users.add(name)
            todo.append(name)
    for path, container in containers(data["panels"]):
        for item in container.get("tiles") or []:
            if item.get("element") in users or users.intersection(reads(item)):
                panels.add(path[1])
        for chip in container.get("chips", []):
            if chip.get("element", chip.get("ref", "").rpartition(".")[0]) in users:
                panels.add(path[1])
    from .command_groups import references
    rooms = [k for k, r in data.get("rooms", {}).items() if isinstance(r, dict)
             and (key in references(r) or key in r.get("lights", []) or key in r.get("sensors", {}).values())]
    return panels, sorted(users - {key}), rooms
