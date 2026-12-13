def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (topic_of)
    b = bound.get("value")
    if not b:
        return None
    out = {"type": "sensor", "title": title, "w": w, "value": topic_of(b.key),
           "unit": conf.get("unit") or b.units or "",
           "digits": int(conf.get("digits", 1))}
    if conf.get("icon"):
        out["icon"] = str(conf["icon"])
    return out
