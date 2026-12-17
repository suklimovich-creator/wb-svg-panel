"""Только проекция опубликованной панели. Здесь нет транспорта команд."""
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
    return (isinstance(opt, dict) and opt.get("mode") == "preview"
            and isinstance(opt.get("panels"), list) and name in opt["panels"]
            and name in cfg.panels and bool(public(name))
            and cfg.panels[name].get("interactive", cfg.get("interactive", False)) is True)


def preview(cfg, name, state, allowed):
    if not enabled(cfg, name):
        raise PermissionError
    catalog = Catalog(cfg, state, allowed)
    rooms = catalog.export()["rooms"]
    elements, bindings = {}, []
    for _, tiles, _, _ in resolve_sections(cfg.panels[name], cfg.panels):
        for tile in tiles:
            if id(tile) not in catalog.source:
                continue
            uid, title, shown, room, aliases, _, _ = catalog.source[id(tile)]
            cap = catalog.targets.get(uid)
            if not cap or not (shown or title or aliases):
                continue
            kind = cap.meta.KIND
            actions = {k: v for k, v in cap.actions(allowed).items() if k in ACTIONS.get(kind, ())}
            if not actions:
                continue
            entry = elements.setdefault(uid, dict(id=uid, type=kind, title=shown or title or aliases[0],
                                                 room=room, aliases=[], actions=actions))
            for alias in [shown, title] + aliases:
                if alias and alias != entry["title"] and alias not in entry["aliases"]:
                    entry["aliases"].append(alias)
            bindings.append(tile)
    used = {e["room"] for e in elements.values()}
    body = dict(schema=1, mode="preview", panel=name, elements=list(elements.values()),
                rooms={k: v for k, v in rooms.items() if k in used}, dictionary=RU)
    # Привязки участвуют только в подписи. Телеметрия в ответ и подпись не входит.
    raw = json.dumps([body, bindings], default=str, ensure_ascii=False).encode()
    body["revision"] = hmac.new(_KEY, raw, hashlib.sha256).hexdigest()
    return body
