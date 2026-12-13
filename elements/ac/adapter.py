def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (AC_FAN_RU, AC_MODE_RU, AC_PAD_FANS, AC_PAD_MODES, _climate_pad, _dev, _info, _num)
    dev = conf.get("device")
    if not dev:
        return _info(title or "Кондиционер", w)
    on = lambda name: _dev(dev, name) + "/on"
    pad = _climate_pad(_dev(dev, "target_temp"), on("target_temp"), _dev(dev, "current_temp"),
                       _num(conf.get("temp_min"), 16), _num(conf.get("temp_max"), 30),
                       _num(conf.get("step"), 1),
                       power=_dev(dev, "power"), power_cmd=on("power"),
                       mode=_dev(dev, "mode"), mode_cmd=on("mode"), modes=AC_PAD_MODES,
                       fan=_dev(dev, "fan_mode"), fan_cmd=on("fan_mode"), fans=AC_PAD_FANS,
                       tone="cool", style="ac",
                       extra={"swing": _dev(dev, "swing_mode"), "swing_cmd": on("swing_mode"),
                              "swing_h": _dev(dev, "swing_h_mode"),
                              "swing_h_cmd": on("swing_h_mode")})
    return _info(title or "Кондиционер", w, _dev(dev, "target_temp"), "°C", 0, pad=pad,
                 lines=[{"topic": _dev(dev, "mode"), "map": AC_MODE_RU},
                        {"label": "сейчас", "topic": _dev(dev, "current_temp"),
                         "unit": "°", "digits": 0},
                        {"label": "вент.", "topic": _dev(dev, "fan_mode"),
                         "map": AC_FAN_RU}],
                 active=_dev(dev, "power"))
