"""Read-only DEV-7. Decisions refer to one exact snapshot, never to MQTT values."""
from collections import defaultdict
import hashlib
import json
import re
import yaml

from .editor_documents import DocumentError
from .editor_model import resolve
from .references import containers, inputs
from .water import water

VIEW = ("title", "icon", "template", "w", "h")
SIMPLE = {"switch", "light", "dimmer", "roller", "curtain", "thermostat", "value", "ac", "fancoil",
          "tv", "chart", "sensor", "scene", "scenes", "camera", "forecast"}
ID = re.compile(r"[\w.-]{1,96}")


def snapshot(doc):
    # The HTTP layer signs this private digest before returning it.
    return file_snapshot(doc.files.items())


def file_snapshot(files):
    rows = sorted((str(p), hashlib.sha256(body).hexdigest()) for p, body in files)
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def dependencies(data):
    usage = defaultdict(lambda: defaultdict(int))
    for _, block in containers(data["panels"]):
        for kind in ("tiles", "chips"):
            for tile in block.get(kind) or []:
                if isinstance(tile, dict):
                    if isinstance(tile.get("element"), str):
                        usage[tile["element"]][kind] += 1
                    if isinstance(tile.get("ref"), str):
                        usage[tile["ref"].rpartition(".")[0]]["refs"] += 1
    for tile in data.get("elements", {}).values():
        for _, _, _, ref in inputs(tile, ()):
            if isinstance(ref, str):
                usage[ref.rpartition(".")[0]]["refs"] += 1
    for room in (data.get("rooms") or {}).values():
        if isinstance(room, dict):
            from .command_groups import references
            for key in list(room.get("sensors", {}).values()) + room.get("lights", []) + references(room):
                usage[key]["rooms"] += 1
    return usage


def protection(doc, keys, fields, safe):
    """Compare original scalar references, never their expanded text alone."""
    from .editor_bindings import locked

    problems, hidden = [], set()
    for key in keys:
        root = ("elements", key)
        node = doc.nodes.get(root)
        if root in doc.includes or not isinstance(node, yaml.MappingNode):
            problems.append(key + " — определение из отдельного файла или ссылки")
        elif any(k.tag.startswith("!") or "${" in k.value for k, _ in node.value):
            problems.append(key + " — подстановка в названии поля")
    for field in fields:
        paths = [("elements", k, field) for k in keys]
        if not any(locked(doc, path) for path in paths):
            continue
        hidden.add(field)
        name = field if isinstance(field, str) and safe(field) else "поле"
        refs = set()
        for path in paths:
            node = doc.nodes.get(path)
            if path in doc.includes:
                problems.append(path[1] + "." + name + " — отдельный файл !include")
                break
            if not isinstance(node, yaml.ScalarNode) or not (
                    node.tag == "!secret" or node.tag == "tag:yaml.org,2002:str" and "${" in node.value):
                problems.append(name + " — разные способы задания или вложенная ссылка")
                break
            folder = doc.origins[path].file.parent if node.tag == "!secret" else None
            refs.add((node.tag, node.value, folder))
        else:
            if len(refs) != 1:
                problems.append(name + " — различаются ссылки или каталоги секретов")
            elif field in (*VIEW, "room", "type", "ref") or field.endswith("_ref"):
                problems.append(name + " — при объединении потребуется изменить ссылку")
    return sorted(set(problems)), hidden


def build(doc, placements, clusters, invalid, policy):
    def safe(key):
        return isinstance(key, str) and ID.fullmatch(key) and not policy.contains(key)

    result = dict(version=1, dry_run=True, rooms=[], groups=[], snapshot=snapshot(doc))
    if invalid or doc.missing_secrets or doc.data.get("schema") not in (2, 3, 4):
        result["blocked"] = "configuration"
        return result
    try:
        data, _ = resolve(doc)
        usage = dependencies(doc.data)
    except (DocumentError, TypeError, KeyError, AttributeError):
        result["blocked"] = "configuration"
        return result
    rooms = data.get("rooms") or {}
    result["rooms"] = sorted(k for k in rooms if safe(k))
    def label(v):
        return policy.label(v, "") if isinstance(v, str) and "${" not in v else ""

    result["schema"] = data["schema"]
    result["labels"] = {k: label(rooms[k].get("title") if isinstance(rooms[k], dict) else rooms[k])
                        for k in result["rooms"]}
    panels = data["panels"]
    result["suggestions"] = {k: label(v.get("title")) or k for k, v in panels.items()
                             if safe(k) and v.get("tiles") and k not in rooms
                             and k not in ("home", "all", "main", "saver") and not k.startswith("wall")}
    defs = data.get("elements", {})
    # Read-only sensors have no control cluster. Equal inputs still require review.
    inputs_index = defaultdict(list)
    for p in placements:
        if p["element"] and not p["control"] and p["sensor"]:
            inputs_index[(p["type"], tuple(sorted(p["sensor"])))].append(p)
    candidates = [g["members"] for g in clusters] + list(inputs_index.values())
    for members in candidates:
        keys = sorted({p["element"] for p in members if p["element"]})
        if len(keys) < 2 or not all(map(safe, keys)):
            continue
        base = members[0]
        specs = [defs[key] for key in keys]
        fields = set().union(*(s.keys() for s in specs))
        changed = {k for k in fields if any((k in spec, type(spec.get(k)), spec.get(k)) !=
                   (k in specs[0], type(specs[0].get(k)), specs[0].get(k)) for spec in specs[1:])}
        roles = sorted({role for p in members for role in p["rolemap"]
                        if p["rolemap"].get(role) != base["rolemap"].get(role)})
        reasons = []
        scopes = defaultdict(set)
        for placement in members:
            if placement["element"]:
                scopes[placement["panel"], placement["section"]].add(placement["element"])
        if any(len(devices) > 1 for devices in scopes.values()):
            reasons.append("same_section")
        if any(not p["element"] for p in members):
            reasons.append("inline")
        if any(p["type"] not in SIMPLE for p in members):
            reasons.append("composite")
        if roles or any(p["read"] != base["read"] or p["write"] != base["write"] for p in members):
            reasons.append("roles")
        if changed - set(VIEW) - {"room"}:
            reasons.append("definition")
        problems, hidden = protection(doc, keys, fields, safe)
        if problems:
            reasons.append("protected")
        bound = [doc.room_bindings.get(("elements", k)) for k in keys]
        assigned = {b.room for b in bound if b and b.room}
        if len(assigned) > 1 or any(b and b.issue == "room_conflict" for b in bound):
            reasons.append("room")
        if any(not safe(r) for r in assigned):
            problems.append("ID комнаты скрыт или имеет неподходящий формат")
            reasons.append("protected")
        # Values and arbitrary extension names must never enter a downloadable report.
        visible = set(VIEW) | {"room", "aliases", "source", "step", "unit", "type", "inverted",
                               "invert", "digits", "sensors", "items", "series", "screen", "interactive",
                               "scale_min", "scale_max", "temp_min", "temp_max", "command_on", "command_off"}
        def compare(spec, field):
            if field not in spec:
                return "Не задано"
            if field in hidden:
                return "Ссылка скрыта"
            if field not in set(VIEW) | {"room", "step", "unit", "digits", "type", "invert", "inverted",
                                        "scale_min", "scale_max", "temp_min", "temp_max"}:
                return "Задано"
            return label(str(spec[field])) if isinstance(spec[field], (str, int, float)) else "Задано"

        details = {}
        for key in keys:
            spec = defs[key]
            places, channels = [], set()
            for item in members:
                if item["element"] != key:
                    continue
                panel, section = item["panel"], item["section"]
                block = panels[panel]
                title = label(block.get("title"))
                location = (title + " · " if title else "") + label(panel)
                if section is not None:
                    block = block["sections"][section]
                    location += " / " + (label(block.get("title")) or str(section + 1))
                tile = block["tiles"][item["index"]]
                places.append(dict(location=location, panel=label(panel), position=item["index"]+1,
                                   imported=[label(x) for x in item["imported_by"]],
                                   title=label(tile.get("title")), w=label(str(tile.get("w","авто"))),
                                   h=label(str(tile.get("h","авто")))))
                if not reasons and not hidden:
                    for role, binding in item["rolemap"].items():
                        for direction, topic in binding.items():
                            if safe(role) and label(topic) and "://" not in topic:
                                channels.add((role, direction, topic))
            details[key] = dict(issues=problems, shared=sorted(f for f in hidden if f in visible and safe(f)) if not problems else [],
                                comparison={f: compare(spec, f) for f in sorted(changed & visible) if safe(f)},
                                title=label(spec.get("title")), description=label(spec.get("description")),
                                places=places, channels=sorted(channels))
        result["groups"].append(dict(ids=keys, details=details, kind=label(base["type"]), reasons=reasons, roles=[r for r in roles if safe(r)],
            differences=sorted({k if k in visible else "other" for k in changed}),
            preserve=sorted(changed.intersection(VIEW)), rooms=sorted(r for r in assigned if safe(r)),
            usage=[dict(id=k, **usage[k]) for k in keys]))
    result["water"] = []
    for key, spec in defs.items():
        if spec.get("type") == "leak" and safe(key):
            rows = water.pick_sensors(spec.get("sensors"), spec.get("channel"))
            result["water"].append(dict(id=key, sensors=len(rows), valves=len(water.valves_of(rows)),
                                        resets=len(water.resets(rows))))
    return result


def confirm(plan, selections, additions=None, *, rooms_only=False, edits=None):
    if plan.get("blocked") or not isinstance(selections, list) or (not selections and not rooms_only):
        raise ValueError
    additions = {} if additions is None else additions
    if not isinstance(additions, dict) or any(
            not ID.fullmatch(k) or k in plan["rooms"] or not isinstance(v, str)
            or not v.strip() or len(v)>96 or "${" in v for k,v in additions.items()):
        raise ValueError
    edits = {} if edits is None else edits
    if not isinstance(edits, dict) or (edits and not rooms_only):
        raise ValueError
    if rooms_only:
        if selections or plan["schema"] != 4 or not (edits or additions):
            raise ValueError
        for key, title in edits.items():
            if key not in plan["rooms"] or title is not None and (
                    not isinstance(title, str) or not title.strip() or len(title)>96 or "${" in title):
                raise ValueError
    seen, changes = set(), []
    for item in selections:
        if not isinstance(item, dict) or set(item) - {"title"} != {"index", "primary", "room"}:
            raise ValueError
        index, main, room = item["index"], item["primary"], item["room"]
        if type(index) is not int or not 0 <= index < len(plan["groups"]):
            raise ValueError
        group = plan["groups"][index]
        if (group["reasons"] or main not in group["ids"] or seen.intersection(group["ids"])
                or not isinstance(room, str) or not ID.fullmatch(room)
                or plan["rooms"] and room not in plan["rooms"] and room not in additions
                or group["rooms"] and room not in group["rooms"]):
            raise ValueError
        title = item.get("title", "")
        if not isinstance(title, str) or len(title)>128 or "${" in title:
            raise ValueError
        seen.update(group["ids"])
        changes.append(dict(primary=main, title=title.strip(), room=room, preserve=group["preserve"], usage=group["usage"],
                            mapping=[dict(old=k, new=main) for k in group["ids"] if k != main]))
    return dict(version=1, dry_run=True, revision=plan["revision"], changes=changes,
                rooms=additions, room_edits=edits,
                retain_external_ids=True)
