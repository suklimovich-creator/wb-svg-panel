"""Public display preferences. A display ID never grants access."""
import re
from .editor_documents import DocumentError

FIELDS = set("title type panel rooms theme lang cols lite saver notifications voice capabilities".split())
ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}")


def valid_caps(caps):
    return (isinstance(caps, dict) and not set(caps) - {"version", "primitives", "gestures", "fonts", "limits"}
            and type(caps.get("version")) is int and caps["version"] == 1
            and all(isinstance(caps.get(k, []), list) and all(isinstance(v, str) and ID.fullmatch(v)
                    for v in caps.get(k, [])) for k in ("primitives", "gestures", "fonts"))
            and isinstance(caps.get("limits", {}), dict)
            and all(isinstance(k, str) and ID.fullmatch(k) and type(v) is int and v >= 0
                    for k, v in caps.get("limits", {}).items()))


def validate(data):
    screens = data.get("screens", {})
    if not isinstance(screens, dict):
        raise DocumentError("screens должен быть словарём")
    for name, spec in screens.items():
        if isinstance(spec, str) or isinstance(spec, dict) and "type" not in spec:
            continue  # legacy ESP32
        if spec == {"type": "revoked"}:
            continue
        if not isinstance(spec, dict) or not isinstance(name, str) or not ID.fullmatch(name):
            raise DocumentError("Проверьте ID и профиль экрана")
        rooms = spec.get("rooms", [])
        if (set(spec) - FIELDS or spec.get("type") not in ("browser", "esp32")
                or not isinstance(spec.get("panel"), str) or spec["panel"] not in data["panels"]
                or not isinstance(spec.get("title"), str) or not spec["title"].strip()
                or not isinstance(rooms, list)
                or any(not isinstance(r, str) or r not in data.get("rooms", {}) for r in rooms)
                or len(set(rooms)) != len(rooms)
                or any(type(spec[k]) is not bool for k in ("voice", "notifications", "lite") if k in spec)
                or "cols" in spec and (type(spec["cols"]) is not int or not 2 <= spec["cols"] <= 9)
                or "saver" in spec and (type(spec["saver"]) is not int or not 0 <= spec["saver"] <= 86400)
                or any(not isinstance(spec[k], str) or not ID.fullmatch(spec[k]) for k in ("lang", "theme") if k in spec)
                or "capabilities" in spec and not valid_caps(spec["capabilities"])):
            raise DocumentError("Проверьте настройки экрана, стартовую панель и список комнат")


def public(spec):
    if isinstance(spec, str):
        return {"panel": spec, "type": "esp32"}
    return dict({"type": "esp32"}, **{k: spec[k] for k in FIELDS if k in spec})


def context(spec):
    rooms = spec.get("rooms", [])
    return {"rooms": rooms, "primary": rooms[0] if rooms else None}


def edit(data, op):
    from .editor_operations import OperationError
    screens = data.get("screens", {})
    key, source, mode = op["screen"], op["source"], op["mode"]
    values = op["fields"]
    if (data.get("schema") != 4 or mode not in ("save", "copy", "replace")
            or not isinstance(values, dict) or set(values) - FIELDS or not isinstance(source, str)
            or values.get("type") not in ("browser", "esp32")):
        raise OperationError("Нужны схема 4 и корректный профиль")
    changes = {}
    if mode != "save":
        if source not in screens or key in screens or public(screens[source])["type"] == "revoked":
            raise OperationError("Выберите исходный профиль и новый ID")
        spec = public(screens[source])
        spec.pop("capabilities", None)
        if mode == "replace":
            changes[source] = {"type": "revoked"}
    else:
        spec = public(screens[key]) if key in screens else {}
        if key in screens and isinstance(screens[key], dict) and set(screens[key]) - FIELDS:
            raise OperationError("Сохраните дополнительные параметры через YAML")
    for k, v in values.items():
        if v is None:
            spec.pop(k, None)
        else:
            spec[k] = v
    spec["panel"] = op["panel"]
    changes[key] = spec
    return (("screens",), changes) if "screens" in data else ((), {"screens": changes})


def next_browser(data):
    screens = data.get("screens", {})
    number = 1
    while "screen-%03d" % number in screens:
        number += 1
    return "screen-%03d" % number
