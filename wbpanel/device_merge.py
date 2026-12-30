"""Publish an explicitly confirmed set of complete library groups."""
from copy import deepcopy
from dataclasses import asdict
import hashlib
import hmac
import json

import yaml

from .editor_documents import DocumentError
from .editor_drafts import Changeset
from .editor_model import tile_lists
from .editor_operations import _node_at, _serialize
from .editor_revisions import Conflict
from .editor_service import SecretPolicy
from .merge_plan import VIEW, snapshot
from .references import containers, inputs


def transform(doc, plan):
    data = deepcopy(doc.data)
    rooms = data.setdefault("rooms", {})
    if rooms.keys() & plan["rooms"].keys():
        raise DocumentError("Комната уже существует")
    rooms.update(plan["rooms"])
    if not plan["changes"]:
        from .editor_bindings import locked
        for key, title in plan["room_edits"].items():
            if locked(doc, ("rooms", key)):
                raise DocumentError("Закрытая комната")
            room = rooms[key]
            if title is None:
                if isinstance(room, dict) and (room.get("sensors") or room.get("lights") or room.get("groups")):
                    raise DocumentError("Есть привязки")
                # Schema validation also checks panels, elements and screen profiles.
                del rooms[key]
            elif isinstance(room, dict):
                room["title"] = title.strip()
            else:
                rooms[key] = title.strip()
        return data
    library = data["elements"]
    data["schema"] = 4
    remap, views = {}, {}
    for change in plan["changes"]:
        primary, room = change["primary"], change["room"]
        if room not in rooms:
            raise DocumentError("Неизвестная комната")
        keys = [primary] + [pair["old"] for pair in change["mapping"]]
        for k in keys:
            remap[k] = primary
            views[k] = {f: library[k][f] for f in VIEW if f in library[k]}
        target = library[primary]
        target["room"] = room
        # A missing override inherits. Move sparse fields to the placements instead.
        for f in VIEW:
            if any(f not in views[k] for k in keys):
                target.pop(f, None)
        if change["title"]:
            target["title"] = change["title"]
        for k in keys[1:]:
            del library[k]

    def ref(obj, field):
        key, _, prop = obj[field].rpartition(".")
        if key in remap:
            obj[field] = remap[key] + "." + prop

    def update_inputs(tile):
        for obj, loc, _, _ in inputs(tile, ()):
            ref(obj, loc[-1])

    for tile in library.values():
        update_inputs(tile)
    for path, block in containers(data["panels"]):
        for kind in ("tiles", "chips"):
            targets = {}
            for item in block.get(kind) or []:
                key = item.get("element")
                if kind == "tiles":
                    if key is None:
                        update_inputs(item)
                        continue
                    if key in remap:
                        target = remap[key]
                        previous = targets.setdefault(target, key)
                        if previous != key:
                            section = block.get("title") or block.get("key") or "Основной раздел"
                            raise DocumentError(
                                f"Панель {path[1]}, {section}. Плитки {previous} и {key} окажутся "
                                "в одном разделе. Уберите одну из них или перенесите в другой раздел.")
                        for f, value in views[key].items():
                            if library[remap[key]].get(f) != value:
                                item.setdefault(f, value)
                else:
                    if "ref" in item:
                        ref(item, "ref")
                if key in remap:
                    item["element"] = remap[key]
    for room in rooms.values():
        if isinstance(room, dict):
            for prop, key in room.get("sensors", {}).items():
                room["sensors"][prop] = remap.get(key, key)
            for group in room.get("groups", {}).values():
                for field in ("include", "exclude"):
                    if field in group:
                        group[field] = list(dict.fromkeys(remap.get(k, k) for k in group[field]))
            if "lights" in room:
                room["lights"] = list(dict.fromkeys(remap.get(k,k) for k in room["lights"]))
    for field in ("switches", "devices"):
        values = (data.get("voice") or {}).get(field, [])
        for i, value in enumerate(values):
            key = value[len("library:"):]
            if value.startswith("library:") and key in remap:
                values[i] = "library:" + remap[key]
    return data


def changeset(doc, updated):
    """Edit original tagged nodes. Never dump a resolved config or a secret."""
    roots = {}

    def node(path):
        origin = doc.origins[path]
        file = origin.file
        if file in doc.secret_files:
            raise DocumentError("Закрытый файл")
        if file not in roots:
            roots[file] = yaml.compose(doc.files[file], Loader=yaml.SafeLoader)
        return _node_at(roots[file], origin.physical_path)

    def fresh(value):
        return yaml.compose(yaml.safe_dump(value, allow_unicode=True, sort_keys=False))

    def patch(path, before, after):
        if before == after:
            return
        if isinstance(before, dict) and isinstance(after, dict):
            if before.keys() != after.keys():
                obj = node(path)
                obj.value[:] = [(k,v) for k,v in obj.value if k.value not in before or k.value in after]
                for k,v in after.items():
                    if k not in before:
                        obj.value.append((fresh(k), fresh(v)))
            for k in before.keys() & after.keys():
                patch(path+(k,), before[k], after[k])
        elif isinstance(before, list) and len(before)==len(after):
            for i, value in enumerate(before):
                patch(path+(i,), value, after[i])
        else:
            obj = node(path)
            if obj.tag.startswith("!") or isinstance(before, str) and "${" in obj.value:
                raise DocumentError("Защищённое поле")
            new = fresh(after)
            obj.tag, obj.value = new.tag, new.value
            if isinstance(obj, yaml.ScalarNode):
                obj.style = new.style

    patch((), doc.data, updated)
    return Changeset({p.relative_to(doc.root.parent): _serialize(root) for p,root in roots.items()})


def apply_plan(service, plan, key, mark=lambda stage: None):
    store = service.store(create=True)
    old, draft = store.draft_with_config(managed=True)
    doc = old.documents
    if hmac.new(key, snapshot(doc).encode(), hashlib.sha256).hexdigest() != plan["revision"]:
        raise Conflict("Конфигурация изменилась")
    mark("load")
    policy = SecretPolicy(old)
    for value in list(plan["rooms"]) + list(plan["rooms"].values()) + list(filter(None, plan.get("room_edits", {}).values())) + [v for c in plan["changes"] for v in (c["title"],c["room"])]:
        if policy.contains(value):
            raise DocumentError("Защищённое поле")
    updated = transform(doc, plan)
    if updated == doc.data:
        raise DocumentError("Нет изменений")
    draft.changeset = changeset(doc, updated)
    mark("transform")
    # Compare resolved tile order, geometry, controls and state bindings.
    def signature(cfg, candidate):
        rows = []
        for path, _, tiles in tile_lists(cfg.panels, legacy=True):
            for i, tile in enumerate(tiles):
                item = deepcopy(tile)
                item.pop("room", None)
                # Compare compiled channels, units and flags after remapping refs.
                for obj, loc, _, _ in inputs(item, ()):
                    del obj[loc[-1]]
                if cfg is old and "title" not in item:
                    key = candidate.documents.data_at(path + (i,)).get("element")
                    for c in plan["changes"]:
                        if c["primary"] == key and c["title"]:
                            item["title"] = c["title"]
                rows.append((path, i, item))
        return rows

    def check(candidate):
        mark("validate")
        if json.dumps(candidate.documents.data, ensure_ascii=False, default=str) != json.dumps(
                updated, ensure_ascii=False, default=str):
            raise DocumentError("Неоднозначное изменение YAML")
        if signature(candidate, candidate) != signature(old, candidate):
            raise DocumentError("Изменились плитки")
        mark("compare")

    summary = " / ".join(", ".join(pair["old"] for pair in change["mapping"]) +
                         " → " + change["primary"] + " · " + change["room"]
                         for change in plan["changes"])
    if plan["rooms"] or plan.get("room_edits"):
        summary += " · Комнаты " + ", ".join(list(plan["rooms"]) + list(plan.get("room_edits", {})))
    return asdict(store.publish(draft, device_merge=summary, check_candidate=check))
