"""One room directory, projected onto each caller's permitted devices."""
import re

from .editor_documents import DocumentError


def validate(spec, elements):
    groups = spec.get("groups", {})
    if not isinstance(groups, dict):
        raise DocumentError("rooms.groups должен быть словарём")
    names = set()
    for name, options in groups.items():
        if not isinstance(options, dict) or set(options) - {"include", "exclude", "aliases"}:
            raise DocumentError("Для группы допустимы include, exclude и aliases")
        for field in ("include", "exclude", "aliases"):
            values = options.get(field, [])
            if (not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values)
                    or len(values) != len(set(values))):
                raise DocumentError("В группе нужны списки непустых строк без повторов")
            if field != "aliases" and any(v not in elements for v in values):
                raise DocumentError("Группа ссылается на неизвестный элемент")
        for label in [name] + options.get("aliases", []):
            if (not isinstance(label, str) or not re.fullmatch(r"[\w -]{1,64}", label)
                    or not label.strip() or label.strip().casefold() in names):
                raise DocumentError("Проверьте имена и синонимы групп комнаты")
            names.add(label.strip().casefold())


def references(room):
    return [key for group in room.get("groups", {}).values()
            for field in ("include", "exclude") for key in group.get(field, [])]


def directory(cfg, rooms, entries):
    from .catalog import field
    result = []
    for room in sorted(rooms):
        spec = cfg.get("rooms")[room]
        spec = spec if isinstance(spec, dict) else {}
        devices = {uid: e for uid, e in entries.items() if e.get("room") == room and e.get("actions")}
        if not devices:
            continue
        def members(keys):
            return {"library:" + key for key in keys} & devices.keys()

        def lighting(uid):
            e = devices[uid]
            return e["type"] in ("light", "dimmer", "switch") and "set_power" in e["actions"]

        lights = (members(spec["lights"]) if spec.get("lights") else
                  {uid for uid, e in devices.items() if e["type"] in ("light", "dimmer")})
        auto = {"свет": lights, "шторы": {uid for uid, e in devices.items()
                                         if e["type"] in ("curtain", "roller")}}
        for label, pattern in (("бра", "бра"), ("споты", "спот(?:ы)?"), ("подсветка", "подсветк[ауи]")):
            auto[label] = {uid for uid, e in devices.items() if lighting(uid)
                           and (e["type"] != "switch" or uid in lights)
                           and any(re.search(r"\b" + pattern + r"\b", s or "", re.I)
                                   for s in [e.get("title")] + e.get("aliases", []))}
        custom = {}
        for label, options in spec.get("groups", {}).items():
            path = ("rooms", room, "groups", label)
            aliases = [a for i, a in enumerate(options.get("aliases", []))
                       if field(cfg.documents, path + ("aliases", i), a)]
            custom[label.strip().casefold()] = (options, aliases)
        for label in sorted(auto.keys() | custom.keys()):
            options, aliases = custom.get(label, ({}, []))
            ids = (auto.get(label, set()) | members(options.get("include", []))) - members(options.get("exclude", []))
            if label == "свет":
                ids = {uid for uid in ids if lighting(uid)}
            if label == "шторы":
                ids = {uid for uid in ids if devices[uid]["type"] in ("curtain", "roller")}
            if ids or label in custom or label in ("свет", "шторы"):
                result.append(dict(room=room, name=label, aliases=aliases, ids=sorted(ids)))
    return result
