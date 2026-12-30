"""Opt-in Voice actions. Token and short-lived plans are never sent to logs."""
from collections import deque
import hmac
import os
import secrets
import time

from flask import request

from . import web
from .device_actions import dispatch, online, prepare, REQUEST
from .state import state
from .voice import enabled, preview
from .web_editor import _origin_allowed

_plans = {}
_recent = deque()
_LIMIT = 128


def token():
    from .extension_keys import read
    value = (os.environ["WB_VOICE_TOKEN"] if "WB_VOICE_TOKEN" in os.environ
             else read(web.config, "voice-access.key"))
    if value == os.environ.get("WB_MCP_TOKEN"):
        return ""
    return value if 32 <= len(value) <= 256 and value.isascii() and value.isprintable() and not any(
        c.isspace() for c in value) else ""


def commands(name, data, browser=False):
    from .web_api import _catalog
    catalog = _catalog()
    projection = preview(web.config, name, state, catalog.allowed, catalog=catalog, screen=data.get("screen"))
    if projection["mode"] != "control" or data["revision"] != projection["revision"]:
        raise LookupError
    if browser:
        from .display_access import restrict
        if not restrict(web.config, data.get("screen"), name, projection):
            raise PermissionError
    permitted = {e["id"]: e["actions"] for e in projection["elements"]}
    actions = data["actions"]
    if not isinstance(actions, list) or not 1 <= len(actions) <= 32:
        raise ValueError
    # One Voice intent, two validated channels. Never change MCP semantics.
    levels, power = [], {}
    readings = {e["id"]: e.get("levels", {}) for e in projection["elements"]}
    for item in actions:
        if isinstance(item, dict) and "expected" in item:
            item = item.copy()  # Keep the original constraint for execution after preview.
            expected = item.pop("expected")
            field = "color_temperature" if item.get("name") == "set_color_temperature" else "brightness"
            if (not isinstance(item.get("uid"), str) or type(expected) not in (int, float)
                    or item.get("name") not in ("set_brightness", "set_color_temperature", "set_power")):
                raise ValueError
            if readings.get(item["uid"], {}).get(field) != expected:
                raise LookupError
        if isinstance(item, dict) and item.get("name") == "turn_on_at":
            uid = item.get("uid")
            if not isinstance(uid, str) or not isinstance(item.get("args"), dict):
                raise ValueError
            if not item["args"].get("percent"):
                raise ValueError
            levels.append(dict(item, name="set_brightness"))
            power[uid] = dict(uid=uid, name="set_power", args={"on": True})
        else:
            levels.append(item)
    pending = prepare(catalog, levels, permitted)
    if not power:
        return pending
    switches = prepare(catalog, list(power.values()), permitted)
    if {t for _, t, _ in pending}.intersection(t for _, t, _ in switches):
        raise ValueError("ambiguous channel")
    by_device = {cmd[0]: cmd for cmd in switches}
    result = []
    for cmd in pending:
        result.append(cmd)
        if cmd[0] in by_device:
            result.append(by_device[cmd[0]])
    return result


def action(name, execute):
    """Call under the same config lock as MCP."""
    from .web import _json
    now = time.monotonic()
    client = request.headers.get("X-Voice-Client", "")
    from .display_access import VOICE
    browser = request.headers.get("X-Voice-Browser") == "1"
    if (not _origin_allowed() or not REQUEST.fullmatch(client) or len(client) < 16
            or not enabled(web.config, name)):
        raise PermissionError
    mode = web.config.get("voice")["mode"]
    if mode == "control":
        key = token()
        if (not key or (browser and not request.cookies.get(VOICE))
                or (not browser and not hmac.compare_digest(
                    request.headers.get("X-Voice-Key", "").encode(), key.encode()))):
            raise PermissionError
    elif mode != "panel" or browser:
        raise PermissionError
    if request.args or not request.is_json or not 0 < (request.content_length or 0) <= 16384:
        raise ValueError
    while _recent and _recent[0] <= now - 60:
        _recent.popleft()
    if len(_recent) >= 60:
        return _json({"error": "limit"}, 429)
    _recent.append(now)
    for k in list(_plans):
        if _plans[k]["expires"] <= now:
            del _plans[k]
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError
    if not execute:
        if set(data) not in ({"revision", "actions"}, {"revision", "actions", "screen"}):
            raise ValueError
        if "screen" in data and not isinstance(data["screen"], str):
            raise ValueError
        if len(_plans) >= _LIMIT:
            return _json({"error": "limit"}, 429)
        pending = commands(name, data, browser)
        online()
        plan = secrets.token_urlsafe(24)
        _plans[plan] = dict(panel=name, mode=mode, browser=browser, client=client, data=data, commands=pending, expires=now+30)
        return _json(dict(plan_id=plan, seconds=30, devices=list(dict.fromkeys(uid for uid, _, _ in pending))))
    if set(data) != {"request_id", "plan_id"} or not all(
            isinstance(v, str) and REQUEST.fullmatch(v) for v in data.values()):
        raise ValueError
    plan = _plans.get(data["plan_id"])
    if not plan or plan["mode"] != mode or plan["browser"] != browser or plan["panel"] != name or plan["client"] != client:
        raise LookupError
    rid = data["request_id"]
    if "request" in plan:
        if plan["request"] != rid:
            raise LookupError
        return _json(plan["result"])
    if any(p.get("request") == rid and p["client"] == client for p in _plans.values()):
        raise LookupError
    pending = commands(name, plan["data"], browser)
    if pending != plan["commands"] or time.monotonic() >= plan["expires"]:
        raise LookupError
    online()
    plan.update(request=rid, expires=now+120, result={"status": "unknown", "results": []})
    results = dispatch(pending)
    status = "sent" if all(r["status"] == "sent" for r in results) else "incomplete"
    plan["result"] = {"status": status, "results": results}
    return _json(plan["result"])


def handle(name, execute):
    try:
        web.config.reload()
        with web.config._lock:
            return action(name, execute)
    except PermissionError:
        return web._json({"error": "denied"}, 403)
    except LookupError:
        return web._json({"error": "stale"}, 409)
    except (ValueError, TypeError, ArithmeticError):
        return web._json({"error": "invalid"}, 400)
    except ConnectionError:
        return web._json({"error": "offline"}, 503)
