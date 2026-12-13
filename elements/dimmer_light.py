def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_c, _light_pad, _limits, _t)
    from wbpanel.semantics import brightness
    lo, hi = brightness(conf, bound)
    out = {"type": "dimmer", "title": title, "w": w,
           "state": _t(bound, "switch"), "state_cmd": _c(bound, "switch"),
           "level": _t(bound, "bright"), "level_cmd": _c(bound, "bright"),
           "max": hi}
    if lo:
        out["min"] = lo
    if kind == "light":
        out["light"] = True
    if kind == "light" and _t(bound, "temp"):
        unit = conf.get("temp_unit", "percent")
        tlo, thi = (0, 100) if unit == "percent" else (
            int(conf.get("temp_min", 2700)), int(conf.get("temp_max", 6500)))
        tlo, thi = _limits(bound, "temp", tlo, thi)
        out.update({"temp": _t(bound, "temp"), "temp_cmd": _c(bound, "temp"),
                    "temp_min": tlo, "temp_max": thi})
    if not out["level"]:
        return None
    pad = _light_pad(conf, bound)
    if pad:
        out["pad"] = {k: v for k, v in pad.items() if v is not None}
    return out
