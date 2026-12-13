"""ESP-адаптер выключателя. Привязка проверяется общим ядром."""
from . import metadata


def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import _t, _c
    state = _t(bound, metadata.ESP["state_role"])
    cmd = _c(bound, metadata.ESP["command_role"])
    out = {"type": metadata.ESP["type"], "title": title, "w": w,
           "state": state, "cmd": cmd}
    if conf.get("invert"):
        out["invert"] = True
    return out if out["state"] else None
