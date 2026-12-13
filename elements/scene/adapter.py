def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_c, _scene_payload)
    cmd = _c(bound, "value")
    # Канал сцены - виртуальный выключатель; если он readonly или задан
    # сырым топиком без адреса команды, нажимать некуда.
    if not cmd:
        return None
    out = {"type": "scene", "title": title, "w": w, "cmd": cmd,
           "payload": _scene_payload(conf, bound)}
    if conf.get("icon"):
        out["icon"] = str(conf["icon"])
    return out
