def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (Calendars, _cal_names, calendars)
    # «Сегодня» и расписание (с 1.77): в раскладке - только откуда брать
    # данные; дела и события приходят отдельно через адрес из поля data,
    # как точки графиков (иначе раскладка менялась бы каждый час).
    out = {"type": "today",
           "title": title or ("Сегодня" if kind == "today" else "Расписание"),
           "w": w}
    if conf.get("list"):
        out["list"] = str(conf["list"])
    calendar_registry = calendars
    if config is not None:
        calendar_registry = Calendars()
        calendar_registry.configure(config)
    names = _cal_names(conf.get("calendars"), calendar_registry)
    if names:
        out["calendars"] = names
    return out
