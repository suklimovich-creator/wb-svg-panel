"""Типовые состояния и действия. Публичный контракт не содержит MQTT-адресов."""
import json
import math
import time
from decimal import Decimal, ROUND_HALF_UP

from .registry import Ctx, REGISTRY, resolve_type
from .semantics import brightness, number, unavailable
from .sources import bind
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
    def __init__(self, conf, state, stale_after):
        cls = REGISTRY[resolve_type(conf, state)]
        self.meta = cls.element.metadata
        self.conf = cls.expand(conf)
        obj = cls()
        self.bound = bind(self.conf, obj.schema(), state, obj)
        self.state = state
        self.age = float(conf.get("stale_after", stale_after))

    def read(self):
        result = {}
        for name, (role, kind) in self.meta.STATES.items():
            b = self.bound.get(role)
            snap = self.state.snapshot(b.key) if b and b.key else None
            reason = "disconnected" if not self.state.connected else unavailable(snap)
            if not reason and time.time() - snap["ts"] > self.age:
                reason = "stale"
            value = None
            if not reason:
                if kind == "power":
                    raw = str(snap["raw"]).strip().lower()
                    if raw in ("1", "true", "on", "yes", "open", "0", "false", "off", "no", "closed"):
                        value = is_on(raw) ^ bool(self.conf.get("invert") and role == "value")
                    else:
                        reason = "invalid"
                else:
                    value = number(snap)
                    if value is None:
                        reason = "invalid"
                    elif kind == "percent":
                        lo, hi = brightness(self.conf, self.bound)
                        value = round(max(0, min(100, 100 * (value - lo) / (hi - lo))), 3)
            result[name] = {"value": value, "reason": reason, "kind": kind}
        return result

    def actions(self, allowed):
        result = {}
        for name, (role, param, kind) in self.meta.ACTIONS.items():
            b = self.bound.get(role)
            if not b or not b.command or b.command not in allowed:
                continue
            if kind == "boolean":
                rule = {"type": "boolean"}
            elif kind == "percent":
                rule = {"type": "number", "minimum": 0, "maximum": 100, "unit": "%"}
            elif kind == "temperature":
                ctx = Ctx(self.conf, self.bound, self.state)
                lo, hi = ctx.limits(role, 5, 35)
                lower, upper = b.limits
                lo = max(lo, lower) if lower is not None else lo
                hi = min(hi, upper) if upper is not None else hi
                step = ctx.step(role)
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
        b = self.bound[role]
        value = args[param]
        if kind == "boolean":
            on = value ^ bool(role == "value" and self.conf.get("invert"))
            payload = str(self.conf.get("command_on" if on else "command_off", "1" if on else "0"))
        else:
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
