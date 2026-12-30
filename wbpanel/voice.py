"""Projection of published device permissions for text parsing and preflight."""
import hashlib
import hmac
import json
import secrets

from elements.voice_ru import ACTIONS, RU
from .assemble import resolve_sections
from .catalog import Catalog, public

_KEY = secrets.token_bytes(32)


def enabled(cfg, name):
    opt = cfg.get("voice")
    if isinstance(opt, dict) and opt.get("mode") in ("control", "panel"):
        from .voice_control import token
        switches = opt.get("switches", [])
        devices = opt.get("devices", [])
        if (not isinstance(devices, list) or not all(isinstance(uid, str) for uid in devices)
                or opt.get("language", "auto") not in ("auto", "ru", "en")
                or cfg.get("schema") != 4 or not isinstance(switches, list)
                or (opt["mode"] == "control" and not token())
                or (opt["mode"] == "panel" and not devices)
                or not all(isinstance(uid, str) for uid in switches)
                or set(opt) - {"mode", "panels", "switches", "recognition", "speak", "devices", "language"}
                or opt.get("recognition", "text") not in ("text", "browser") or type(opt.get("speak", False)) is not bool):
            return False
    return (isinstance(opt, dict) and opt.get("mode") in ("preview", "control", "panel")
            and isinstance(opt.get("panels"), list) and name in opt["panels"]
            and name in cfg.panels and bool(public(name))
            and cfg.panels[name].get("interactive", cfg.get("interactive", False)) is True)


def preview(cfg, name, state, allowed, *, catalog=None, screen=None):
    if not enabled(cfg, name):
        raise PermissionError
    catalog = catalog or Catalog(cfg, state, allowed)
    opt = cfg.get("voice")
    mode = "control" if opt["mode"] == "panel" else opt["mode"]
    rooms = catalog.export(with_groups=False)["rooms"]
    elements, bindings = available(cfg, name, catalog, opt)
    used = {e["room"] for e in elements.values()}
    body = dict(schema=1, mode=mode, panel=name, elements=list(elements.values()),
                rooms={k: v for k, v in rooms.items() if k in used}, dictionary=RU)
    if opt["mode"] == "panel":
        body["panel_access"] = True
    body.update(recognition="browser" if opt.get("recognition") == "browser" else "text",
                speak=opt.get("speak") is True)
    if cfg.get("schema") == 4:
        # Project only writable devices on this panel, in their resolved room.
        groups = {}
        for r in used:
            room = (cfg.get("rooms") or {}).get(r)
            if isinstance(room, dict) and room.get("lights"):
                groups[r] = [uid for key in room["lights"] for uid in ["library:" + key]
                             if uid in elements and elements[uid]["room"] == r
                             and "set_power" in elements[uid]["actions"]]
        body["room_lights"] = groups
        if screen:
            profile = (cfg.get("screens") or {}).get(screen)
            if isinstance(profile, dict) and profile.get("type") == "browser":
                if profile.get("voice") is False:
                    body.update(elements=[], mode="preview", recognition="text", speak=False)
                else:
                    body["context"] = [r for r in profile.get("rooms", []) if r in body["rooms"]]
                    body["language"] = "en" if profile.get("lang") == "en" else "ru"
            if body.get("context"):
                body["lights"] = list(dict.fromkeys(uid for r in body["context"] for uid in groups.get(r, [])))
            elif isinstance(profile, dict) and not profile.get("rooms"):
                body.pop("context", None)
        if body["elements"]:
            from .command_groups import directory
            body["groups"] = directory(cfg, body["rooms"], elements)
            panel_room = cfg.panels[name].get("room")
            if panel_room in body["rooms"]:
                body["panel_room"] = panel_room
            if screen and isinstance(profile, dict) and profile.get("panel") == name and len(profile.get("rooms", [])) == 1:
                if profile["rooms"][0] in body["rooms"]:
                    body["screen_room"] = profile["rooms"][0]
    if opt.get("language") in ("ru", "en"):
        body["voice_language"] = opt["language"]
    # Привязки участвуют только в подписи. Уровни света не влияют на ревизию.
    if mode == "control":
        from .merge_plan import snapshot
        bindings.append(snapshot(cfg.documents))
    raw = json.dumps([body, bindings], default=str, ensure_ascii=False).encode()
    body["revision"] = hmac.new(_KEY, raw, hashlib.sha256).hexdigest()
    for entry in body["elements"]:
        if entry["type"] not in ("light", "dimmer"):
            continue
        readings = catalog.targets[entry["id"]].read()
        for field in ("brightness", "color_temperature"):
            sample = readings.get(field)
            if "set_" + field in entry["actions"] and sample and not sample["reason"]:
                entry.setdefault("levels", {})[field] = sample["value"]
    return body


def available(cfg, name, catalog, opt):
    """Same capability and placement checks for the manager and Voice."""
    mode = opt.get("mode", "preview")
    elements, bindings = {}, []
    for _, tiles, _, _ in resolve_sections(cfg.panels[name], cfg.panels):
        for tile in tiles:
            if catalog.writable is not None and id(tile) not in catalog.writable:
                continue
            if id(tile) not in catalog.source:
                continue
            uid, title, shown, room, aliases, _, _ = catalog.source[id(tile)]
            cap = catalog.targets.get(uid)
            if not cap or not (shown or title or aliases or cap.meta.KIND == "scenes"):
                continue
            kind = cap.meta.KIND
            if kind in ("scene", "scenes", "tv", "valve") and mode != "preview" and uid not in opt.get("devices", []):
                continue
            if "devices" in opt and (not isinstance(opt["devices"], list) or uid not in opt["devices"]):
                continue
            if mode in ("control", "panel") and kind == "switch" and uid not in opt.get("switches", []):
                continue
            actions = {k: v for k, v in catalog.items[uid]["actions"].items() if k in ACTIONS.get(kind, ())}
            if not actions:
                continue
            entry = elements.setdefault(uid, dict(id=uid, type=kind, title=shown or title or (aliases[0] if aliases else "Сцены"),
                                                 room=room, aliases=[], actions=actions))
            for action in ("set_mode", "set_fan"):
                if action in actions:
                    role, param, _ = cap.meta.ACTIONS[action]
                    options = cap.options[role]
                    labels = {}
                    for key in actions[action]["properties"][param]["enum"]:
                        option = options[key]
                        labels[key] = str(option.get("title", key) if isinstance(option, dict) else option)
                    entry.setdefault("options", {})[action] = labels
            if kind == "scenes":
                names = catalog.scene_titles.get(id(tile), {})
                choices = actions["run_scene"]["properties"]["scene"]["enum"]
                entry["scenes"] = [{"key": k, "title": names.get(k, k)} for k in choices]
            for alias in [shown, title] + aliases:
                if alias and alias != entry["title"] and alias not in entry["aliases"]:
                    entry["aliases"].append(alias)
            bindings.append(tile)
    return elements, bindings
