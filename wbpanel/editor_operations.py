"""Apply structural operations to unresolved, provenance-addressed YAML nodes."""

from copy import deepcopy
import math
import re

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from . import yamlx
from .editor_drafts import Changeset
from .editor_model import CUSTOM_TILE_ID, PLACEMENT, address, addresses, next_tile_id, placement_id, reserve_tile_id
from .editor_migration import _entry_nodes, _mapping, _scalar, block_copy, inline_tile, field_node
from .editor_documents import DocumentError, INLINE_SCHEMAS

STR = "tag:yaml.org,2002:str"
NODE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
NODE_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)
MAP = "tag:yaml.org,2002:map"
SEQ = "tag:yaml.org,2002:seq"
_INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class OperationError(DocumentError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def list_at(data, panel, section):
    panels = data["panels"]
    if panel not in panels:
        raise OperationError("Панель не найдена", "panel")
    container = panels[panel]
    path = ("panels", panel)
    if section is not None:
        sections = container.get("sections") or []
        if type(section) is not int or not 0 <= section < len(sections):
            raise OperationError("Раздел не найден", "section")
        container = sections[section]
        if not isinstance(container, dict) or "from" in container or "tiles" not in container:
            raise OperationError("Раздел доступен только для чтения", "section")
        path += ("sections", section)
    return path, container


def _node_at(root, path):
    node = root
    for key in path:
        if isinstance(node, SequenceNode) and type(key) is int:
            node = node.value[key]
        elif isinstance(node, MappingNode):
            matches = [value for name, value in node.value
                       if name.tag == STR and name.value == key]
            if len(matches) != 1:
                raise OperationError("YAML-путь нельзя изменить однозначно")
            node = matches[0]
        else:
            raise OperationError("YAML-путь нельзя изменить однозначно")
    return node


def _placement(fields):
    if not isinstance(fields, dict) or not fields or fields.keys() - PLACEMENT:
        raise OperationError("Допустимы только w, h и title", "fields")
    for field, value in fields.items():
        if field == "title":
            if (not isinstance(value, str) or len(value) > 512 or "${" in value
                    or _INVALID_TEXT.search(value)
                    or value.lstrip().startswith(("!secret", "!include"))):
                raise OperationError("Требуется обычный текст до 512 символов", field)
        elif value is not None and (type(value) not in (int, float)
                                    or not 0.5 <= value <= 32
                                    or not math.isfinite(value)
                                    or value * 2 != int(value * 2)):
            raise OperationError("Размер от 0,5 до 32 с шагом 0,5", field)


def set_fields(node, target, fields):
    for key, value in fields.items():
        if value is None or value == "":
            target.pop(key, None)
            node.value[:] = [(k, v) for k, v in node.value if k.value != key]
        elif target.get(key) != value:
            target[key] = value
            new = yaml.SafeDumper("").represent_data(value)
            for i, (k, _v) in enumerate(node.value):
                if k.tag == STR and k.value == key:
                    node.value[i] = (k, new)
                    break
            else:
                node.value.append((ScalarNode(STR, key), new))


OP_FIELDS = {
    "move_instances": {"ids", "destination"},
    "remove_instances": {"ids"},
    "update_instances": {"ids", "fields"},
    "add_instance": {"element"},
    "remove_instance": {"id"},
    "move_instance": {"id", "direction"},
    "place_instance": {"id", "index"},
    "update_instance": {"id", "fields"},
    "update_binding": {"id", "fields"},
    "update_panel": {"fields"},
    "update_section": {"fields"},
}


def validate(operation):
    if not isinstance(operation, dict) or not isinstance(operation.get("op"), str):
        raise OperationError("Требуется структурная операция")
    kind = operation["op"]
    if kind == "create_element":
        if (set(operation) != {"op", "element", "type"} or
                not isinstance(operation["element"], str) or not CUSTOM_TILE_ID.fullmatch(operation["element"]) or
                not isinstance(operation["type"], str)):
            raise OperationError("Укажите тип и ID: до 64 латинских букв, цифр, дефисов и подчёркиваний")
        return
    if kind == "remove_element":
        if set(operation) != {"op", "element"} or not isinstance(operation["element"], str) or not operation["element"]:
            raise OperationError("Укажите элемент библиотеки", "element")
        return
    if kind == "update_element":
        if (set(operation) != {"op", "element", "fields"} or not isinstance(operation["element"], str)
                or not isinstance(operation["fields"], dict) or not operation["fields"]):
            raise OperationError("Требуются элемент и изменённые свойства")
        return
    from .editor_structure import FIELDS, validate_structure
    fields = OP_FIELDS.get(kind, FIELDS.get(kind))
    required = fields | {"op", "panel", "section"} if fields is not None else set()
    optional = {"id"} if kind == "add_instance" else set()
    if fields is None or not required <= operation.keys() <= required | optional:
        raise OperationError("Неизвестная операция или лишние поля")
    for key in ("panel", "element", "id"):
        if key not in operation:
            continue
        value = operation[key]
        if not isinstance(value, str) or not value:
            raise OperationError("Требуется непустая строка", key)
        if value.startswith(("/", "\\")) or ".." in value.replace("\\", "/").split("/"):
            raise OperationError("Требуется идентификатор из конфигурации", key)
    if kind in FIELDS:
        validate_structure(operation)
    if kind == "add_instance":
        if "id" in operation and not CUSTOM_TILE_ID.fullmatch(operation["id"]):
            raise OperationError("ID: до 64 латинских букв, цифр, дефисов и подчёркиваний", "id")
    if operation["section"] is not None and type(operation["section"]) is not int:
        raise OperationError("Требуется номер раздела", "section")
    if kind == "place_instance" and type(operation["index"]) is not int:
        raise OperationError("Нужен номер позиции", "index")
    if kind == "move_instance" and operation["direction"] not in ("up", "down"):
        raise OperationError("Допустимы направления up и down", "direction")
    if kind == "update_binding" and (not isinstance(operation["fields"], dict) or not operation["fields"]):
        raise OperationError("Укажите поля привязки", "fields")
    if kind == "update_instance":
        fields = operation["fields"]
        if isinstance(fields, dict) and fields.keys() & {"icon", "template"}:
            for k, value in fields.items():
                _placement({"title" if k in ("icon", "template") else k: value})
        else:
            _placement(fields)
    elif kind in ("update_panel", "update_section"):
        from .editor_settings import validate_settings
        validate_settings(operation)


def apply(config, changeset, operation, originals):
    """Return staged bytes, expected resolved tree and a value-free event."""
    validate(operation)
    from .editor_structure import FIELDS, apply_structure
    if operation["op"] in ("move_instances", "remove_instances", "update_instances"):
        return batch(config, changeset, operation, originals)
    if operation["op"] == "create_element":
        from .editor_bindings import create_element
        return create_element(config.documents, changeset, operation, originals)
    if operation["op"] == "remove_element":
        from .editor_bindings import remove_element
        return remove_element(config.documents, changeset, operation, originals)
    if operation["op"] == "update_element":
        from .editor_bindings import apply_element
        return apply_element(config, changeset, operation, originals)
    if operation["op"] in FIELDS:
        return apply_structure(config, changeset, operation, originals)
    if operation["op"] in ("update_panel", "update_section"):
        from .editor_settings import apply_settings
        return apply_settings(config, changeset, operation, originals)
    if operation["op"] == "update_binding":
        from .editor_bindings import apply_binding
        return apply_binding(config, changeset, operation, originals)
    doc = config.documents
    expected = deepcopy(doc.data)
    panel, section, kind = (operation[k] for k in ("panel", "section", "op"))
    path, container = list_at(expected, panel, section)
    tiles = container.get("tiles", [])
    list_path = path + ("tiles",)
    stable_id = operation.get("id")
    if kind != "add_instance":
        try:
            origin = config.tile_origin(stable_id)
        except KeyError:
            raise OperationError("Экземпляр не найден", "id") from None
        if origin.logical_path[:-1] != list_path:
            raise OperationError("Экземпляр находится в другом списке", "id")
        index = origin.logical_path[-1]
    inline = config.get("schema") in INLINE_SCHEMAS
    if kind == "add_instance":
        element = operation.get("element")
        library = expected.get("elements", {})
        if element in library:
            definition = library[element]
            source_path = ("elements", element)
        elif inline and ("tile", element) in config.origins:
            source_path = config.tile_origin(element).logical_path
            definition = doc.data_at(source_path)
            if "element" in definition:
                definition = {**library[definition["element"]], **definition}
        else:
            raise OperationError("Источник плитки не найден", "element")
        occupied = {key for category, key in config.origins if category == "tile"}
        if stable_id in occupied:
            raise OperationError("Такой ID уже занят", "id")
        compact_id = placement_id(panel, {"element": element}, section)
        if not inline and any(t.get("element") == element for t in tiles):
            raise OperationError("Этот элемент уже размещён в выбранном разделе", "element")
        if not inline and stable_id is not None:
            raise OperationError("Для ссылки на библиотеку отдельный id не нужен", "id")
        compact = not inline
        if compact:
            stable_id = compact_id
        elif stable_id is None and config.get("schema") == 4 and element in library:
            # Allocate an address once. Future moves retain it even if the scope changes.
            probe = deepcopy(expected)
            _, dest = list_at(probe, panel, section)
            for i, existing in enumerate(dest.get("tiles", [])):
                existing["id"] = doc.placement_ids[list_path + (i,)]
            dest.setdefault("tiles", []).append({"element": element})
            stable_id = addresses(probe)[list_path + (len(tiles),)]
        elif stable_id is None:
            stable_id = next_tile_id(definition, occupied | set(library) | set(
                expected.get("last_tile_ids", {}).values()))
    if kind != "update_instance":
        origin = doc.origins.get(list_path) or doc.origins[path]

    if origin.file.name == yamlx.SECRETS_NAME:
        raise OperationError("Файл секретов доступен только для чтения")
    root = yaml.compose(doc.files[origin.file], Loader=NODE_LOADER)
    node = _node_at(root, origin.physical_path)
    logical = origin.logical_path
    actual = doc.nodes[logical]
    if node.tag != actual.tag:
        raise OperationError("Размещение с таким YAML-тегом доступно только для чтения")

    event = {"op": kind, "panel": panel, "section": section, "id": stable_id}
    if kind == "add_instance" and compact:
        event["element"] = element
    elif kind != "add_instance" and "id" not in tiles[index]:
        event["element"] = tiles[index]["element"]
    if kind == "update_instance":
        if not isinstance(node, MappingNode) or node.tag != MAP:
            raise OperationError("Экземпляр должен быть YAML-словарём")
        fields = operation["fields"]
        if fields.keys() & {"icon", "template"} and (doc.data.get("schema") != 4 or "element" not in tiles[index]):
            raise OperationError("Локальный вид доступен в схеме 4 для плиток библиотеки")
        event["fields"] = sorted(fields)
        set_fields(node, tiles[index], fields)
    else:
        if logical != list_path:
            if not isinstance(node, MappingNode) or node.tag != MAP:
                raise OperationError("Список нельзя добавить в этот YAML-узел")
            sequence = SequenceNode(SEQ, [])
            node.value.append((ScalarNode(STR, "tiles"), sequence))
            node = sequence
            container["tiles"] = tiles
        if not isinstance(node, SequenceNode) or node.tag != SEQ:
            raise OperationError("Размещение должно быть YAML-списком")
        pin_addresses(doc, list_path, tiles, node.value)
        if kind == "add_instance":
            if not inline or (config.get("schema") == 4 and source_path[0] == "elements"):
                entry = {"element": element} if compact else {"id": stable_id, "element": element}
                # Freeze library defaults at creation; absent sizes retain type defaults.
                entry.update({key: definition[key] for key in ("w", "h") if key in definition})
                fields = {key: field_node(doc, source_path + (key,), origin.file.parent)
                          for key in ("w", "h") if key in definition}
                entry_node = _mapping([(key, fields[key] if key in ("w", "h") else _scalar(value))
                                       for key, value in entry.items()])
            else:
                if source_path[0] == "elements":
                    fields = list(_entry_nodes(doc, source_path, origin.file.parent))
                else:
                    fields = list(inline_tile(config, source_path, origin.file.parent).items())
                entry_node = _mapping([("id", _scalar(stable_id)), *fields])
                entry = {"id": stable_id, **{key: value for key, value in definition.items()
                                             if key not in {"id", "element"}}}
            tiles.append(entry)
            node.value.append(entry_node)
        elif kind == "remove_instance":
            node.value.pop(index)
            tiles.pop(index)
        elif kind == "place_instance":
            dest = operation["index"]
            if not 0 <= dest < len(tiles):
                raise OperationError("Позиция вне списка", "index")
            for values in (tiles, node.value):
                values.insert(dest, values.pop(index))
            event["index"] = dest
        else:
            other = index + (-1 if operation["direction"] == "up" else 1)
            if not 0 <= other < len(tiles):
                raise OperationError("Достигнут край списка", "direction")
            for values in (tiles, node.value):
                values[index], values[other] = values[other], values[index]
            event["direction"] = operation["direction"]

    relative = origin.file.relative_to(doc.root.parent)
    files = dict(changeset._files)
    original = originals.get(relative, doc.files[origin.file])
    counters = expected.get("last_tile_ids", {})
    if inline and kind == "add_instance" and reserve_tile_id(counters, stable_id):
        expected["last_tile_ids"] = counters
        config_root = root if origin.file == doc.root else yaml.compose(
            doc.files[doc.root], Loader=NODE_LOADER)
        if not isinstance(config_root, MappingNode) or any(k.value == "<<" for k, _ in config_root.value):
            raise OperationError("Счётчик ID требует обычный корневой YAML-словарь", "id")
        config_root.value[:] = [(k, v) for k, v in config_root.value if k.value != "last_tile_ids"]
        config_root.value.append((_scalar("last_tile_ids"),
                                  _mapping((k, _scalar(v)) for k, v in counters.items())))
        if config_root is not root:
            files[doc.root.relative_to(doc.root.parent)] = _serialize(config_root)
    if expected != doc.data:
        body = _serialize(block_copy(root, origin.file.parent, origin.file.parent) if inline else root)
        baseline = _serialize(yaml.compose(original, Loader=NODE_LOADER))
        if body == baseline:
            files.pop(relative, None)
        else:
            files[relative] = body
    return Changeset(files), expected, dict(event, file=relative.name), relative, original


def _serialize(node):
    return yaml.serialize(node, Dumper=NODE_DUMPER, allow_unicode=True).encode("utf-8")


def pin_addresses(doc, path, tiles, nodes):
    """Persist implicit IDs before a structural edit can change repeat suffixes."""
    if doc.data.get("schema") == 4:
        for i, (tile, node) in enumerate(zip(tiles, nodes)):
            if "id" not in tile:
                if node.tag != MAP:
                    raise OperationError("Перенесите включённую плитку в её файле")
                set_fields(node, tile, {"id": doc.placement_ids[path + (i,)]})


def batch(config, changeset, op, originals):
    """Edit a group in one candidate. Both lists may share the same YAML file."""
    doc = config.documents
    data = deepcopy(doc.data)
    roots = {}
    files = dict(changeset._files)
    src, section = op["panel"], op["section"]
    ids = op["ids"]
    if (not isinstance(ids, list) or not ids or not all(isinstance(k, str) and k for k in ids)
            or len(set(ids)) != len(ids)):
        raise OperationError("Нужны разные ID плиток")

    def get_list(panel, part):
        if not isinstance(panel, str):
            raise OperationError("Неверная панель")
        path, obj = list_at(data, panel, part)
        key = path + ("tiles",)
        origin = doc.origins.get(key)
        if not origin or origin.file.name == yamlx.SECRETS_NAME or origin.logical_path != key:
            raise OperationError("Нужен собственный список плиток")
        if origin.file not in roots:
            roots[origin.file] = yaml.compose(doc.files[origin.file], Loader=NODE_LOADER)
        seq = _node_at(roots[origin.file], origin.physical_path)
        if seq.tag != SEQ or not isinstance(seq, SequenceNode):
            raise OperationError("Список доступен только для чтения")
        if op["op"] != "update_instances":
            pin_addresses(doc, key, obj["tiles"], seq.value)
        return obj["tiles"], seq.value, origin.file

    items, nodes, source = get_list(src, section)
    selected = set(ids)
    original_ids = [address(doc, src, section, i, t) for i, t in enumerate(items)]
    indices = [i for i, uid in enumerate(original_ids) if uid in selected]
    if len(indices) != len(ids):
        raise OperationError("Выбранные плитки должны быть в одном списке")
    event = dict(op=op["op"], panel=src, section=section, file=source.name, ids=ids)
    if op["op"] == "update_instances":
        fields = op["fields"]
        _placement(fields)
        if "title" in fields:
            raise OperationError("Групповая правка доступна только для размеров")
        for i in indices:
            if nodes[i].tag != MAP:
                raise OperationError("Размер включённой плитки измените отдельно")
            set_fields(nodes[i], items[i], fields)
    else:
        moving = [(items[i], nodes[i]) for i in indices]
        for i in reversed(indices):
            items.pop(i)
            nodes.pop(i)
        if op["op"] == "move_instances":
            dest = op["destination"]
            if not isinstance(dest, dict) or set(dest) != {"panel", "section", "before"}:
                raise OperationError("Укажите назначение")
            target, part, before = dest["panel"], dest["section"], dest["before"]
            other, seq, file = get_list(target, part)
            keys = ([uid for uid in original_ids if uid not in selected] if other is items else
                    [address(doc, target, part, i, t) for i, t in enumerate(other)])
            if before is not None and before not in keys:
                raise OperationError("Точка вставки изменилась")
            idx = len(keys) if before is None else keys.index(before)
            mapped = {}
            for pos, (tile, node) in zip(indices, moving):
                if data.get("schema") == 4:
                    uid = original_ids[pos]
                else:
                    uid = placement_id(target, tile, part)
                if uid in keys:
                    raise OperationError("Такая плитка уже есть в месте назначения")
                keys.append(uid)
                mapped[original_ids[pos]] = uid
                seq.insert(idx, block_copy(node, source.parent, file.parent))
                other.insert(idx, tile)
                idx += 1
            event.update(new_panel=target, id_map=mapped)
    for file, root in roots.items():
        relative = file.relative_to(doc.root.parent)
        original = originals.get(relative, doc.files[file])
        body = _serialize(root)
        if body == _serialize(yaml.compose(original, Loader=NODE_LOADER)):
            files.pop(relative, None)
        else:
            files[relative] = body
    relative = source.relative_to(doc.root.parent)
    return Changeset(files), data, event, relative, originals.get(relative, doc.files[source])
