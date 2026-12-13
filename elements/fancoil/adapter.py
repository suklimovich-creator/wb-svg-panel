def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_c, _climate_pad, _fancoil_opts, _info, _scale, _t, _table_map)
    from wbpanel.tiles_fancoil import FANCOIL_FAN_STATES, FANCOIL_FANS, FANCOIL_MODES
    lo, hi, step = _scale(conf, bound, "target", 16, 30, 0.5)
    pad = _climate_pad(_t(bound, "target"), _c(bound, "target"), _t(bound, "current"),
                       lo, hi, step, power=_t(bound, "switch"), power_cmd=_c(bound, "switch"),
                       mode=_t(bound, "mode"), mode_cmd=_c(bound, "mode"),
                       modes=_fancoil_opts(conf.get("modes"), FANCOIL_MODES, True),
                       fan=_t(bound, "fan"), fan_cmd=_c(bound, "fan"),
                       fans=_fancoil_opts(conf.get("fans"), FANCOIL_FANS))
    return _info(title or "Фанкойл", w, _t(bound, "target"), "°C", 1, pad=pad,
                 lines=[{"topic": _t(bound, "mode"),
                         "map": _table_map(conf.get("modes"), FANCOIL_MODES)},
                        {"label": "сейчас", "topic": _t(bound, "current"),
                         "unit": "°", "digits": 1},
                        {"label": "скорость", "topic": _t(bound, "fan_state"),
                         "map": _table_map(conf.get("fan_states"), FANCOIL_FAN_STATES)}],
                 active=_t(bound, "switch"))
