"""Read-only DEV-7. Decisions refer to one exact snapshot, never to MQTT values."""
from collections import defaultdict
import hashlib
import json
import re

from .editor_documents import DocumentError
from .editor_model import resolve
from .references import containers, inputs
from .water import water

VIEW = ("title", "icon", "template", "w", "h")
SIMPLE = {"switch", "light", "dimmer", "roller", "curtain", "thermostat", "value", "ac", "fancoil"}
ID = re.compile(r"[\w.-]{1,96}")


def snapshot(doc):
    # The HTTP layer signs this private digest before returning it.
    rows = [(str(p), hashlib.sha256(body).hexdigest()) for p, body in sorted(doc.files.items())]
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
            for key in list(room.get("sensors", {}).values()) + room.get("lights", []):
                usage[key]["rooms"] += 1
    return usage


def build(doc, placements, clusters, invalid, policy):
    from .editor_bindings import locked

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
        if any(not p["element"] for p in members):
            reasons.append("inline")
        if any(p["type"] not in SIMPLE for p in members):
            reasons.append("composite")
        if roles or any(p["read"] != base["read"] or p["write"] != base["write"] for p in members):
            reasons.append("roles")
        if changed - set(VIEW) - {"room"}:
            reasons.append("definition")
        if any(locked(doc, ("elements", k)) for k in keys):
            reasons.append("protected")
        bound = [doc.room_bindings.get(("elements", k)) for k in keys]
        assigned = {b.room for b in bound if b and b.room}
        if len(assigned) > 1 or any(b and b.issue == "room_conflict" for b in bound):
            reasons.append("room")
        if any(not safe(r) for r in assigned):
            reasons.append("protected")
        # Values and arbitrary extension names must never enter a downloadable report.
        visible = set(VIEW) | {"room", "aliases", "source", "step", "unit", "type", "inverted",
                               "invert", "digits", "sensors", "items", "series", "screen", "interactive",
                               "scale_min", "scale_max", "temp_min", "temp_max", "command_on", "command_off"}
        result["groups"].append(dict(ids=keys, reasons=reasons, roles=[r for r in roles if safe(r)],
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


def confirm(plan, selections):
    if plan.get("blocked") or not isinstance(selections, list) or not selections:
        raise ValueError
    seen, changes = set(), []
    for item in selections:
        if not isinstance(item, dict) or set(item) != {"index", "primary", "room"}:
            raise ValueError
        index, main, room = item["index"], item["primary"], item["room"]
        if type(index) is not int or not 0 <= index < len(plan["groups"]):
            raise ValueError
        group = plan["groups"][index]
        if (group["reasons"] or main not in group["ids"] or seen.intersection(group["ids"])
                or not isinstance(room, str) or not ID.fullmatch(room)
                or plan["rooms"] and room not in plan["rooms"]
                or group["rooms"] and room not in group["rooms"]):
            raise ValueError
        seen.update(group["ids"])
        changes.append(dict(primary=main, room=room, preserve=group["preserve"], usage=group["usage"],
                            mapping=[dict(old=k, new=main) for k in group["ids"] if k != main]))
    return dict(version=1, dry_run=True, revision=plan["revision"], changes=changes,
                retain_external_ids=True)
