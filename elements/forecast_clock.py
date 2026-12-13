def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_dev)
    # Погода (с 1.77) и часы (с 1.77.3): текущие каналы устройства и
    # ряды прогноза. Значения экран читает из MQTT, время - локально,
    # поэтому раскладка не меняется ни от показаний, ни каждую минуту.
    dev = conf.get("device") or "weather"
    out = {"type": "clock" if kind == "clock" else "weather",
           "title": title or ("Часы" if kind == "clock" else "Погода"), "w": w,
           "period": (conf.get("period") or "24h").strip().lower(),
           "temp": _dev(dev, "temperature"), "desc": _dev(dev, "description"),
           "hum": _dev(dev, "humidity"), "press": _dev(dev, "pressure"),
           "wind": _dev(dev, "windspeed"),
           "tmin": _dev(dev, "temp_min_12h"), "tmax": _dev(dev, "temp_max_12h"),
           "series": {"temp": _dev(dev, "temp_series"),
                      "code": _dev(dev, "code_series"),
                      "prob": _dev(dev, "precip_prob_series"),
                      "cloud": _dev(dev, "cloud_series"),
                      "start": _dev(dev, "forecast_start")},
           "daily": {"start": _dev(dev, "daily_start"),
                     "tmax": _dev(dev, "daily_tmax_series"),
                     "tmin": _dev(dev, "daily_tmin_series"),
                     "code": _dev(dev, "daily_code_series"),
                     "precip": _dev(dev, "daily_precip_series"),
                     "prob": _dev(dev, "daily_prob_series")}}
    if kind == "clock":
        view = conf.get("view")
        out["view"] = view if view in ("clock", "clock_weather", "weather") else "clock_weather"
        # Как ставить таймер с часов (с 1.96). Пока экраны умеют только
        # барабаны: остальные значения зарезервированы и читаются как drums.
        picker = conf.get("timer_picker")
        out["timer_picker"] = picker if picker in ("drums", "dial", "rings", "tape") else "drums"
    return out
