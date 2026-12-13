def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (TV_STATE_RU, _dev, _info, tv_apps)
    # Телевизор (с 1.77): плитка со статусом и пульт kind=tv. Адреса
    # кнопок экран собирает сам из base и имён контролов моста wb-tv.
    dev = conf.get("device")
    if not dev:
        return _info(title or "Телевизор", w, note="не настроен")
    base = _dev(dev, "")
    apps = [{"title": name, "cmd": "%s%s/on" % (base, control)}
            for control, name in tv_apps(conf)]
    pad = {"kind": "tv", "base": base, "state": _dev(dev, "power"),
           "link": _dev(dev, "online"), "app": _dev(dev, "current_app"),
           "mode": _dev(dev, "state"),
           "states": {str(k): v for k, v in TV_STATE_RU.items()},
           "apps": apps}
    return {"type": "tv", "title": title or "Телевизор", "w": w,
            "state": pad["state"], "link": pad["link"], "app": pad["app"],
            "mode": pad["mode"], "states": pad["states"],
            "pad": {k: v for k, v in pad.items() if v not in (None, [], "")}}
