"""One validation and MQTT dispatch path for MCP and approved Voice plans."""
import json
import re
import time

from . import stats
from .state import state

# Access only under web.config._lock. Never evict a live receipt to make space.
_receipts = {}
REQUEST = re.compile(r"[A-Za-z0-9_-]{1,96}")


def prepare(catalog, actions, permitted=None):
    if not isinstance(actions, list) or not 1 <= len(actions) <= 32:
        raise ValueError("group")
    devices, topics, commands = {}, set(), []
    for item in actions:
        if not isinstance(item, dict) or set(item) != {"uid", "name", "args"}:
            raise ValueError("action")
        uid, name, args = item["uid"], item["name"], item["args"]
        if not isinstance(uid, str) or not isinstance(name, str) or uid not in catalog.targets:
            raise PermissionError("element")
        if permitted is not None and name not in permitted.get(uid, {}):
            raise PermissionError("scope")
        # Validate even repeated entries: Python considers True == 1.
        topic, payload = catalog.targets[uid].command(name, args, catalog.allowed)
        if not topic or topic not in catalog.allowed:
            raise PermissionError("channel")
        if uid in devices:
            if devices[uid] != (name, args):
                raise ValueError("conflicting actions")
            continue
        if topic in topics:
            raise ValueError("ambiguous channel")
        devices[uid] = (name, args)
        topics.add(topic)
        commands.append((uid, topic, payload))
    return commands


def online():
    from . import web
    if not web.mqtt_client or not state.connected:
        raise ConnectionError("disconnected")


def dispatch(commands):
    from . import web
    results = [{"uid": uid, "status": "skipped", "confirmed": False} for uid, _, _ in commands]
    for row, (_, topic, value) in zip(results, commands):
        try:
            online()
            row["status"] = "unknown"
            result = web.mqtt_client.publish(topic, value)
            if getattr(result, "rc", 0):
                break
            row["status"] = "sent"
            stats.inc("publish")
        except Exception:
            # Delivery may already have happened. Never retry a partial group.
            break
    return results


def single(catalog, uid, name, args, request_id):
    commands = prepare(catalog, [dict(uid=uid, name=name, args=args)])
    if request_id != "":
        if not isinstance(request_id, str) or not REQUEST.fullmatch(request_id):
            raise ValueError("request_id")
        now = time.monotonic()
        for key in list(_receipts):
            if _receipts[key][0] <= now:
                del _receipts[key]
        signature = json.dumps([uid, name, args, commands], sort_keys=True)
        if request_id in _receipts:
            _, old, status = _receipts[request_id]
            if old != signature:
                raise ValueError("request_id")
            if status != "sent":
                raise ConnectionError("unknown")
            return {"status": status, "confirmed": False}
        if len(_receipts) >= 512:
            raise ValueError("busy")
        _receipts[request_id] = (now + 120, signature, "unknown")
    result = dispatch(commands)[0]
    if result["status"] != "sent":
        raise ConnectionError("publish")
    if request_id:
        _receipts[request_id] = (now + 120, signature, "sent")
    return {"status": "sent", "confirmed": False}
