"""Bindings for the browser. Rebuild the same command as the tile on each write."""
import hashlib
import json
import math
import re

from .commands import cmd_attrs

KINDS = {"switch", "scene", "dimmer", "light", "thermostat", "curtain", "roller", "ac", "fancoil"}
ROLES = {"topic", "bright", "temp", "mode_topic", "stop", "ac_target", "ac_mode",
         "ac_fan", "ac_swing", "ac_swing_h", "ac_quiet"}
LIMITS = {"min", "max", "step", "bright_min", "bright_max", "temp_unit", "temp_max",
          "temp_lo", "temp_hi", "ac_lo", "ac_hi", "ac_step", "ac_modes", "ac_fans",
          "mode_on", "mode_off", "on", "off", "stop_value"}


def revision(name, kind, cmd):
    bindings = {k: v for k, v in cmd.items() if k in ROLES or k in LIMITS}
    data = json.dumps([name, kind, cmd["i"], bindings], sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:24]


def bind(name, tiles):
    from urllib.parse import quote
    for tile in tiles:
        cmd = tile.get("cmd")
        if not cmd or tile["kind"] not in KINDS:
            continue
        prefix = "@v2/%s/t%s/%s/" % (quote(name, safe=""), cmd["i"], revision(name, tile["kind"], cmd))
        public = {k: prefix + k if k in ROLES and v else v for k, v in cmd.items()}
        tile["attrs"] = cmd_attrs(dict(tile, cmd=public))


def valid(kind, cmd, role, value):
    def number(lo, hi, step=None):
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", value):
            return False
        x = float(value)
        if not math.isfinite(x) or not float(lo) <= x <= float(hi):
            return False
        if not step:
            return True
        units = (x - float(lo)) / float(step)
        return abs(units - round(units)) < 1e-6

    if role == "topic":
        if kind == "thermostat":
            return number(cmd.get("min", 5), cmd.get("max", 35), cmd.get("step"))
        if kind in ("curtain", "roller") and cmd.get("pad") in ("curtain", "roller"):
            return number(0, 100)
        return value in (cmd.get("on"), cmd.get("off"))
    if role == "bright":
        return number(cmd.get("bright_min", 0), cmd.get("bright_max", 100))
    if role == "temp":
        if cmd.get("temp_unit") == "percent":
            return number(0, cmd.get("temp_max", 100))
        return number(cmd.get("temp_lo", 2700), cmd.get("temp_hi", 6500))
    if role == "ac_target":
        return number(cmd["ac_lo"], cmd["ac_hi"], cmd.get("ac_step"))
    if role in ("ac_mode", "ac_fan") and cmd.get(role + "s"):
        return value in [item.split("|")[0] for item in cmd[role + "s"].split(";") if item]
    return value in {
        "stop": [cmd.get("stop_value", "1")],
        "mode_topic": [cmd.get("mode_on"), cmd.get("mode_off")],
        "ac_mode": ["cool", "heat", "dry", "fan_only", "auto"],
        "ac_fan": ["low", "medium", "high", "auto"],
        "ac_quiet": ["0", "1"],
        "ac_swing": ["auto", "upper", "position_2", "position_3", "position_4", "bottom", "off"],
        "ac_swing_h": ["auto", "position_7", "position_6", "position_1", "position_5", "position_4"],
    }.get(role, [])


def resolve(cfg, state, history, name, body):
    from .web_tiles import panel_tiles
    from .assemble import build_tile
    from .registry import resolve_type, writable_of
    if not isinstance(body, dict) or set(body) != {"slot", "action", "revision", "args"}:
        raise ValueError
    slot, role, args = body["slot"], body["action"], body["args"]
    if (not isinstance(slot, str) or not re.fullmatch(r"t(0|[1-9]\d{0,6})", slot)
            or not isinstance(role, str) or role not in ROLES
            or not isinstance(args, dict) or set(args) != {"value"}
            or not isinstance(args["value"], str) or not 0 < len(args["value"]) <= 32):
        raise ValueError
    panel = cfg.panels.get(name)
    if not panel or panel.get("interactive", cfg.get("interactive", False)) is not True:
        raise PermissionError
    index = int(slot[1:])
    items = panel_tiles(panel, cfg.panels)
    if index >= len(items) or resolve_type(items[index], state) not in KINDS:
        raise LookupError
    conf = items[index]
    from .catalog import writable_placements
    writable = writable_placements(cfg)
    if writable is not None and id(conf) not in writable:
        raise PermissionError
    tile = build_tile(conf, index, 0, 0, 170, 170, panel, state, history, True, cfg=cfg)
    cmd = tile.get("cmd")
    if not cmd or not cmd.get(role) or cmd[role] not in writable_of(conf, state):
        raise PermissionError
    if body["revision"] != revision(name, tile["kind"], cmd):
        raise LookupError
    if not valid(tile["kind"], cmd, role, args["value"]):
        raise ValueError
    return cmd[role], args["value"]
