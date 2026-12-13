def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (HEAT_MODE, HEAT_NOW, _c, _climate_pad, _info, _scale, _t)
    lo, hi, step = _scale(conf, bound, "target", 14, 30, 0.5)
    pad = _climate_pad(_t(bound, "target"), _c(bound, "target"), _t(bound, "current"),
                       lo, hi, step, power=_t(bound, "mode"), power_cmd=_c(bound, "mode"),
                       on=str(conf.get("command_mode_on", "1")),
                       off=str(conf.get("command_mode_off", "0")),
                       state=_t(bound, "state"),
                       states={str(k): v for k, v in HEAT_NOW.items()})
    return _info(title or "Термостат", w, _t(bound, "target"), "°C", 1,
                 lines=[{"label": "сейчас", "topic": _t(bound, "current"),
                         "unit": "°", "digits": 1},
                        {"topic": _t(bound, "mode"),
                         "map": {str(k): v for k, v in HEAT_MODE.items()}}],
                 active=_t(bound, "state"), pad=pad)
