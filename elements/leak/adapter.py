def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (Water, _info, _t, topic_of, water)
    # Протечки (с 1.77): датчики списком (экран рисует чипы сам),
    # общий флаг тревоги и адреса сброса из раздела water.
    water_registry = water
    if config is not None:
        water_registry = Water()
        water_registry.configure(config)
    sensors = water_registry.pick_sensors(conf.get("sensors"), conf.get("channel"))
    rows = []
    for s in sensors:
        topic = topic_of(s.get("channel"))
        if topic:
            rows.append({"topic": topic, "title": str(s.get("title") or "")})
    alarm = _t(bound, "alarm")
    if not rows and not alarm:
        return _info(title or "Протечки", w, note="не заданы датчики")
    resets = list(water_registry.resets(sensors))
    b = bound.get("reset")
    if b and b.command and b.command not in resets:
        resets.append(b.command)
    pad = {"kind": "leak", "reset": resets}
    out = {"type": "leak", "title": title or "Протечки", "w": w,
           "icon": str(conf.get("icon") or "leak"), "sensors": rows,
           "pad": {k: v for k, v in pad.items() if v not in (None, [], "")}}
    if alarm:
        out["alarm"] = alarm
    return out
