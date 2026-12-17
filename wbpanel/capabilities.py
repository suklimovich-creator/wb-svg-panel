"""Типовые состояния и действия. Публичный контракт не содержит MQTT-адресов."""
import json
import math
import time
from decimal import Decimal, ROUND_HALF_UP

from .registry import Ctx, REGISTRY, resolve_type
from .semantics import brightness, number, unavailable
from .sources import bind, Bound, denied
from .roles import Role
from .state import is_on


def validate(schema, args):
    """Подмножество JSON Schema, используемое декларациями действий."""
    props = schema["properties"]
    if not isinstance(args, dict) or args.keys() != props.keys():
        raise ValueError("arguments")
    for key, rule in props.items():
        value = args[key]
        if rule["type"] == "boolean":
            if type(value) is not bool:
                raise ValueError("boolean")
        elif rule["type"] == "number":
            if type(value) not in (int, float) or not rule["minimum"] <= value <= rule["maximum"]:
                raise ValueError("range")
            if "step" in rule:
                delta = Decimal(str(value)) - Decimal(str(rule["minimum"]))
                if delta % Decimal(str(rule["step"])):
                    raise ValueError("step")
        elif rule["type"] == "string":
            if not isinstance(value, str):
                raise ValueError("string")
        else:
            raise ValueError("type")
        if "enum" in rule and value not in rule["enum"]:
            raise ValueError("enum")


def check_device(binding, payload):
    if not payload or len(payload) > 32:
        raise ValueError("payload")
    for key in ("enum", "validValues"):
        options = binding.meta.get(key)
        if options is None:
            continue
        if isinstance(options, str):
            options = json.loads(options)
        if not isinstance(options, (list, dict)) or payload not in {str(x) for x in options}:
            raise ValueError("device enum")


class Capability:
    def __init__(self, conf, state, stale_after, scenes=()):
        cls = REGISTRY[resolve_type(conf, state)]
        self.meta = cls.element.metadata
        self.conf = cls.expand(conf)
        obj = cls()
        self.bound = bind(self.conf, obj.schema(), state, obj)
        self.state = state
        self.options = {}
        if self.meta.KIND in ("ac", "tv"):
            from .tiles import AC_MODE_RU, AC_FAN_RU
            from .tiles_devicewide import TV_KEYS
            dev = self.conf.get("device")
            if dev:
                writes = obj.writes(self.conf)
                keys = [r for r, _ in self.meta.STATES.values()]
                if self.meta.KIND == "tv":
                    keys.extend(TV_KEYS)
                    self.options["key"] = TV_KEYS
                else:
                    self.options.update(mode=AC_MODE_RU, fan_mode=AC_FAN_RU)
                for name in keys:
                    key = "%s/%s" % (dev, name)
                    topic = "/devices/%s/controls/%s/on" % (dev, name)
                    cmd = topic if topic in writes and not denied(state.meta.get(topic, {})) else None
                    self.bound[name] = Bound(Role(name), key, cmd, state.meta.get(key))
        elif self.meta.KIND == "fancoil":
            modes, fans, _ = obj.tables(Ctx(self.conf, self.bound, state))
            self.options.update(mode=dict(modes), fan=dict(fans))
        self.scenes = {}
        for title, item in scenes:
            # Одинаковые названия не должны выбирать случайную кнопку.
            self.scenes[title] = (None if title in self.scenes else
                                  Capability(dict(item, type="scene"), state, stale_after))
        if self.meta.KIND == "curtain" and "left" in self.bound:
            self.bound["target"] = self.bound["left"]
        self.age = float(conf.get("stale_after", stale_after))

    def color_limits(self):
        lo = float(self.conf.get("temp_min", 2700))
        hi = float(self.conf.get("temp_max", 6500))
        if not (0 < lo < hi and math.isfinite(hi)):
            raise ValueError("color range")
        return lo, hi

    def color_scale(self):
        if str(self.conf.get("temp_unit", "kelvin")).lower() == "percent":
            top = float(self.bound["temp"].limits[1] or 100)
            if not math.isfinite(top) or top <= 0:
                raise ValueError("color scale")
            return top
        return None

    def read(self):
        result = {}
        if hasattr(self.meta, "SERIES_STATE"):
            for i, series in enumerate(self.conf.get("series") or []):
                if not isinstance(series, dict) or not isinstance(series.get("channel"), str):
                    continue
                channel = series.get("channel")
                snap = self.state.snapshot(channel) if channel else None
                reason = "disconnected" if not self.state.connected else unavailable(snap)
                if not reason and time.time() - snap["ts"] > self.age:
                    reason = "stale"
                value = None if reason else number(snap)
                result[self.meta.SERIES_STATE % (i + 1)] = dict(kind="number", value=value,
                                                     reason=reason or ("invalid" if value is None else None))
        for name, (role, kind) in self.meta.STATES.items():
            b = self.bound.get(role)
            snap = self.state.snapshot(b.key) if b and b.key else None
            reason = "disconnected" if not self.state.connected else unavailable(snap)
            if not reason and time.time() - snap["ts"] > self.age:
                reason = "stale"
            value = None
            if not reason:
                if kind == "option":
                    raw = str(snap["raw"]).strip()
                    if raw in self.options.get(role, ()):
                        value = raw
                    else:
                        reason = "invalid"
                elif kind == "power":
                    raw = str(snap["raw"]).strip().lower()
                    if raw in ("1", "true", "on", "yes", "open", "0", "false", "off", "no", "closed"):
                        value = is_on(raw) ^ bool(self.conf.get("invert") and role == "value")
                    else:
                        reason = "invalid"
                else:
                    value = number(snap)
                    if value is None:
                        reason = "invalid"
                    elif kind == "position" and self.conf.get("inverted"):
                        value = 100 - value
                    elif kind == "kelvin" and self.color_scale():
                        lo, hi = self.color_limits()
                        value = round(lo + (hi - lo) * max(0, min(1, value / self.color_scale())))
                    elif kind == "percent":
                        lo, hi = brightness(self.conf, self.bound)
                        value = round(max(0, min(100, 100 * (value - lo) / (hi - lo))), 3)
            result[name] = {"value": value, "reason": reason, "kind": kind}
        if self.meta.KIND == "leak" and self.state.connected:
            from .tiles_water import _sensors, water
            snaps = []
            water.leak(self.state, _sensors(self.conf), snaps)
            alarm = self.bound.get("alarm")
            if alarm and alarm.key:
                snaps.append(self.state.snapshot(alarm.key))
            if snaps:
                reason = next((unavailable(s) for s in snaps if unavailable(s)), None)
                if not reason and any(time.time() - s["ts"] > self.age for s in snaps):
                    reason = "stale"
                wet = any(is_on(s["raw"]) for s in snaps if not unavailable(s))
                result["alarm"].update(value=wet if wet or not reason else None, reason=reason)
        return result

    def actions(self, allowed):
        result = {}
        for name, (role, param, kind) in self.meta.ACTIONS.items():
            b = self.bound.get(role)
            can_write = bool(b and b.command and b.command in allowed)
            if kind == "key":
                choices = [k for k in self.options.get(role, ()) if self.bound[k].command in allowed]
                if not choices:
                    continue
                rule = {"type": "string", "enum": choices}
            elif kind == "choice":
                choices = [key for key, cap in self.scenes.items()
                           if cap and cap.actions(allowed)]
                if not choices:
                    continue
                rule = {"type": "string", "enum": choices}
            elif kind == "cover":
                choices = ["open", "close"] if can_write else []
                stop = self.bound.get("stop")
                if stop and stop.command and stop.command in allowed:
                    choices.append("stop")
                if not choices:
                    continue
                rule = {"type": "string", "enum": choices}
            elif not can_write:
                continue
            elif kind == "option":
                choices = []
                for item in self.options.get(role, ()):
                    try:
                        check_device(b, item)
                        choices.append(item)
                    except ValueError:
                        continue
                if not choices:
                    continue
                rule = {"type": "string", "enum": choices}
            elif kind in ("trigger", "close"):
                result[name] = {"type": "object", "properties": {}, "required": [],
                                "additionalProperties": False}
                continue
            elif kind == "kelvin":
                lo, hi = self.color_limits()
                rule = {"type": "number", "minimum": lo, "maximum": hi, "unit": "K"}
            elif kind == "boolean":
                rule = {"type": "boolean"}
            elif kind in ("percent", "position"):
                rule = {"type": "number", "minimum": 0, "maximum": 100, "unit": "%"}
            elif kind == "temperature":
                ctx = Ctx(self.conf, self.bound, self.state)
                if self.meta.KIND in ("ac", "fancoil"):
                    lo, hi = float(ctx.opt("temp_min", 16)), float(ctx.opt("temp_max", 30))
                else:
                    lo, hi = ctx.limits(role, 5, 35)
                lower, upper = b.limits
                lo = max(lo, lower) if lower is not None else lo
                hi = min(hi, upper) if upper is not None else hi
                step = ctx.step(role, 1 if self.meta.KIND == "ac" else 0.5)
                if not all(map(math.isfinite, (lo, hi, step))) or hi <= lo or step <= 0:
                    continue
                rule = {"type": "number", "minimum": lo, "maximum": hi, "step": step, "unit": "°C"}
            else:
                continue
            result[name] = {"type": "object", "properties": {param: rule},
                            "required": [param], "additionalProperties": False}
        return result

    def command(self, name, args, allowed):
        schema = self.actions(allowed).get(name)
        if not schema:
            raise PermissionError("action")
        validate(schema, args)
        role, param, kind = self.meta.ACTIONS[name]
        value = args[param] if param else None
        if kind == "choice":
            return self.scenes[value].command(name, {}, allowed)
        b = self.bound[value if kind == "key" else "stop" if kind == "cover" and value == "stop" else role]
        if kind == "key":
            payload = "1"
        elif kind == "option":
            payload = value
        elif kind == "close":
            from .tiles_water import Valve
            payload = Valve().pad(Ctx(self.conf, self.bound, self.state), {})["off"]
        elif kind == "trigger":
            from .tiles_basic import Scene
            payload = Scene()._form(Ctx(self.conf, self.bound, self.state))
        elif kind == "cover":
            default = {"open": "100", "close": "0", "stop": "2"}
            payload = str(self.conf.get("command_" + value, default[value]))
        elif kind == "boolean":
            on = value ^ bool(role == "value" and self.conf.get("invert"))
            payload = str(self.conf.get("command_on" if on else "command_off", "1" if on else "0"))
        else:
            if kind == "position" and self.conf.get("inverted"):
                value = 100 - value
            if kind == "kelvin" and self.color_scale():
                lo, hi = self.color_limits()
                value = math.floor((value - lo) * self.color_scale() / (hi - lo) + 0.5)
            value = Decimal(str(value))
            if kind == "percent":
                lo, hi = map(lambda x: Decimal(str(x)), brightness(self.conf, self.bound))
                step = Decimal(str(b.step or 1))
                if not step.is_finite() or step <= 0:
                    raise ValueError("step")
                units = ((hi - lo) * value / 100 / step).to_integral_value(rounding=ROUND_HALF_UP)
                value = lo + min(units, (hi - lo) // step) * step
            low, high = b.limits
            if ((low is not None and value < Decimal(str(low))) or
                    (high is not None and value > Decimal(str(high)))):
                raise ValueError("device range")
            if b.step and (value - Decimal(str(low or 0))) % Decimal(str(b.step)):
                raise ValueError("device step")
            payload = format(value.normalize(), "f")
        check_device(b, payload)
        return b.command, payload
